CC := gcc


CFLAGS  := -Wall -Wextra -fPIC -std=c99 -O0
LDFLAGS :=  -lm 

TARGET_FOLDER := ./build
PY_PKG_FOLDER := ../tck

SOURCES := tck.c
OBJECTS := $(patsubst %.c,$(TARGET_FOLDER)/%.o,$(SOURCES))
DEPS    := $(OBJECTS:.o=.d)

all: $(TARGET_FOLDER)/libtck.so $(TARGET_FOLDER)/tck.h

$(TARGET_FOLDER):
	mkdir -p $(TARGET_FOLDER)
$(TARGET_FOLDER)/%.o: %.c | $(TARGET_FOLDER)
	$(CC) $(CFLAGS) -c -o $@ $<
$(TARGET_FOLDER)/libtck.so: $(OBJECTS)
	$(CC) -shared -o $@ -Wl,-soname,libtck.so  $(OBJECTS) $(LDFLAGS)

-include $(DEPS)

cffi: $(TARGET_FOLDER)/tck.h
$(TARGET_FOLDER)/tck.h: tck.h | $(TARGET_FOLDER)
	python3 -c "import re; lines=open('tck.h').readlines(); print(''.join([line for line in lines if not re.search(r'^\s*#', line)]))" \
	| $(CC) -E -C -P -o $@ -

install: all cffi
	@if [ ! -d "$(PY_PKG_FOLDER)" ]; then \
		echo "ERROR: '$(PY_PKG_FOLDER)' does not exist" >&2; \
		exit 1; \
	fi
	cp -f $(TARGET_FOLDER)/libtck.so $(PY_PKG_FOLDER)/libtck.so
	cp -f $(TARGET_FOLDER)/tck.h $(PY_PKG_FOLDER)/

clean:
	rm -rf $(TARGET_FOLDER)

.PHONY: all cffi install clean
