from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd
from cffi import FFI

_ffi = FFI()


_PKG_DIR = os.path.dirname(os.path.abspath(__file__))
_LIB = _ffi.dlopen(os.path.join(_PKG_DIR, "libtck.so"))
with open(os.path.join(_PKG_DIR, "tck.h"),'r') as reader:
    _ffi.cdef(reader.read())
    


def _frames_tail_close(a: pd.DataFrame, b: pd.DataFrame, rtol: float, atol: float) -> bool:
    if len(a) != len(b) or list(a.columns) != list(b.columns):
        return False
    for col in a.columns:
        va = a[col].to_numpy()
        vb = b[col].to_numpy()
        if np.issubdtype(va.dtype, np.number) and np.issubdtype(vb.dtype, np.number):
            if not np.allclose(va, vb, rtol=rtol, atol=atol, equal_nan=True):
                return False
        else:
            if not np.array_equal(va, vb):
                return False
    return True


def _first_changed_row(base: pd.DataFrame, perturbed: pd.DataFrame, rtol: float, atol: float) -> int:
    n = len(base)
    first_diff = n
    for col in base.columns:
        va = base[col].to_numpy()
        vb = perturbed[col].to_numpy()
        if np.issubdtype(va.dtype, np.number) and np.issubdtype(vb.dtype, np.number):
            diff_mask = ~np.isclose(va, vb, rtol=rtol, atol=atol, equal_nan=True)
        else:
            diff_mask = va != vb
        idx = np.flatnonzero(diff_mask)
        if idx.size > 0 and idx[0] < first_diff:
            first_diff = int(idx[0])
    return first_diff

def _max_leading_nan_run(df: pd.DataFrame) -> int:
    """Largest count of leading NaNs across numeric columns."""
    max_run = 0
    for col in df.columns:
        arr = df[col].to_numpy()
        if not np.issubdtype(arr.dtype, np.number):
            continue
        run = 0
        for is_nan in np.isnan(arr):
            if is_nan:
                run += 1
            else:
                break
        if run > max_run:
            max_run = run
    return max_run


def _has_all_nan_col(df: pd.DataFrame) -> bool:
    return any(df[col].isna().all() for col in df.columns)


def _longest_nan_run(df: pd.DataFrame) -> int:
    """Longest contiguous NaN run across any column in df."""
    max_run = 0
    for col in df.columns:
        arr = df[col].to_numpy()
        if np.issubdtype(arr.dtype, np.number):
            is_nan = np.isnan(arr)
        elif np.issubdtype(arr.dtype, np.floating) or arr.dtype == object:
            is_nan = pd.isna(arr)
        else:
            continue

        run = 0
        for flag in is_nan:
            if flag:
                run += 1
                if run > max_run:
                    max_run = run
            else:
                run = 0
    return max_run

@dataclass
class _PyView:
    view_idx: int
    timeframe: float
    length: int
    callback: Callable[[pd.DataFrame], None]
    epoch_np: np.ndarray
    base_np:np.ndarray #base df an continous numpy array
    o_np: np.ndarray
    h_np: np.ndarray
    l_np: np.ndarray
    c_np: np.ndarray
    dirty_tail: int
    min_input_len: int
    full_df: pd.DataFrame
    extra_cols: list[str]
    extra_arrays: dict[str, np.ndarray]
    index_name: str | None

    def __str__(self)->str:
        return f"View(timeframe={int(self.timeframe)}, length={self.length})"
        


class TCK:
    def __init__(
        self,
        modfunc: Callable[[pd.DataFrame], pd.DataFrame],
        arena_bytes: int = 64 * 1024 * 1024,
        rtol: float = 1e-4,
        atol: float = 1e-5,
        max_iterations: int = 100,
        min_search_gap: int = 10,
    ):
        self._eng = _LIB.tck_create(arena_bytes)
        self._modfunc = modfunc
        self._rtol = rtol
        self._atol = atol
        self._max_iterations = max_iterations
        self._min_search_gap = max(1, int(min_search_gap))
        self._views: list[_PyView] = []
        self._shifted_buf = np.zeros(8, dtype=np.uint8)
        self._shifted_ptr = _ffi.cast("uint8_t *", self._shifted_buf.ctypes.data)

    def close(self) -> None:
        if getattr(self, "_eng", None) is not None:
            _LIB.tck_destroy(self._eng)
            self._eng = None

    def __del__(self):
        self.close()

    def _ensure_shifted_capacity(self, count: int) -> None:
        if count > len(self._shifted_buf):
            new_cap = max(count, len(self._shifted_buf) * 2)
            self._shifted_buf = np.zeros(new_cap, dtype=np.uint8)
            self._shifted_ptr = _ffi.cast("uint8_t *", self._shifted_buf.ctypes.data)
            
    def _calibrate_window(
        self,
        raw_df: pd.DataFrame,
    ) -> tuple[pd.DataFrame, int, int]:
        n = len(raw_df)
        if n < 1:
            raise ValueError(f"Need at least 1 row, got {n}")

        base_out = self._modfunc(raw_df)
        longest_nan = _longest_nan_run(base_out)

        if longest_nan >= n:
            raise ValueError(
                f"Longest NaN run ({longest_nan}) reached DataFrame length ({n}); "
                "no valid non-NaN window available"
            )
        

        min_input_len = min(n, longest_nan + 1)
        dirty_tail = 1
        return base_out, dirty_tail, min_input_len
    
    def add_view(
        self,
        df: pd.DataFrame,
        timeframe: float,
        callback: Callable[[pd.DataFrame,float], None],
    ) -> int:
        required = ("o", "h", "l", "c")
        for col in required:
            if col not in df.columns:
                raise ValueError(f"DataFrame missing required column '{col}'")

        epoch_in = np.ascontiguousarray(df.index.to_numpy(dtype=np.float64), dtype=np.float64)
        o_in = np.ascontiguousarray(df["o"].to_numpy(dtype=np.float32), dtype=np.float32)
        h_in = np.ascontiguousarray(df["h"].to_numpy(dtype=np.float32), dtype=np.float32)
        l_in = np.ascontiguousarray(df["l"].to_numpy(dtype=np.float32), dtype=np.float32)
        c_in = np.ascontiguousarray(df["c"].to_numpy(dtype=np.float32), dtype=np.float32)
        n = len(epoch_in)

        view_idx = int(_LIB.tck_add_view(
            self._eng,
            float(timeframe),
            n,
            _ffi.cast("const double *", epoch_in.ctypes.data),
            _ffi.cast("const float *", o_in.ctypes.data),
            _ffi.cast("const float *", h_in.ctypes.data),
            _ffi.cast("const float *", l_in.ctypes.data),
            _ffi.cast("const float *", c_in.ctypes.data),
        ))

        self._ensure_shifted_capacity(view_idx + 1)

        ptrs = _LIB.tck_get_view_ptrs(self._eng, view_idx)
        epoch_np = np.frombuffer(_ffi.buffer(ptrs.epoch, n * 8), dtype=np.float64)
        base_np=np.frombuffer(_ffi.buffer(ptrs.o, n * 4*4), dtype=np.float32)
        o_np = np.frombuffer(_ffi.buffer(ptrs.o, n * 4), dtype=np.float32)
        h_np = np.frombuffer(_ffi.buffer(ptrs.h, n * 4), dtype=np.float32)
        l_np = np.frombuffer(_ffi.buffer(ptrs.l, n * 4), dtype=np.float32)
        c_np = np.frombuffer(_ffi.buffer(ptrs.c, n * 4), dtype=np.float32)

        idx_name = df.index.name
        raw_view_df = pd.DataFrame(
            {"o": o_np, "h": h_np, "l": l_np, "c": c_np},
            index=pd.Index(epoch_np, name=idx_name, copy=False),
            copy=False,
        )
        base_out, dirty_tail, min_input_len = self._calibrate_window(raw_view_df)


        extra_cols = [col for col in base_out.columns if col not in required]
        extra_arrays: dict[str, np.ndarray] = {}
        data_dict: dict[str, np.ndarray] = {}

        for col in base_out.columns:
            if col == "o":
                data_dict["o"] = o_np
            elif col == "h":
                data_dict["h"] = h_np
            elif col == "l":
                data_dict["l"] = l_np
            elif col == "c":
                data_dict["c"] = c_np
            else:
                arr = np.ascontiguousarray(base_out[col].to_numpy(copy=True))
                extra_arrays[col] = arr
                data_dict[col] = arr

        full_df = pd.DataFrame(
            data_dict,
            index=pd.Index(epoch_np, name=idx_name, copy=False),
            copy=False,
        )

        py_view = _PyView(
            view_idx=view_idx,
            timeframe=float(timeframe),
            length=n,
            callback=callback,
            epoch_np=epoch_np,
            base_np=base_np,
            o_np=o_np,
            h_np=h_np,
            l_np=l_np,
            c_np=c_np,
            dirty_tail=dirty_tail,
            min_input_len=min_input_len,
            full_df=full_df,
            extra_cols=extra_cols,
            extra_arrays=extra_arrays,
            index_name=idx_name,
        )
        self._views.append(py_view)
        callback(py_view)
        return py_view

    
    def __add_tick__(self, epoch: float, price: float) -> None:
        _LIB.tck_add_tick(
            self._eng,
            float(epoch),
            float(price),
            self._shifted_ptr,
        )

        for i, v in enumerate(self._views):
            shifted = bool(self._shifted_buf[i])
            if shifted and v.length > 1:
                for col in v.extra_cols:
                    arr = v.extra_arrays[col]
                    arr[:-1] = arr[1:]

            w = v.min_input_len
            win_df = pd.DataFrame(
                {
                    "o": v.o_np[-w:],
                    "h": v.h_np[-w:],
                    "l": v.l_np[-w:],
                    "c": v.c_np[-w:],
                },
                index=pd.Index(v.epoch_np[-w:], name=v.index_name, copy=False),
                copy=False,
            )

            tail_out = self._modfunc(win_df)

            dt = v.dirty_tail
            
            for col in v.extra_cols:
                v.extra_arrays[col][-dt:] = tail_out[col].to_numpy()[-dt:]

            v.full_df.index = pd.Index(v.epoch_np, name=v.index_name, copy=False)
            v.callback(v)
        




