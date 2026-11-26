from setuptools import find_packages, setup

setup(
    name="tck",
    version="0.1.0",
    packages=find_packages(),
    package_data={
        "tck": ["libtck.so", "tck.h"],
    },
    include_package_data=True,
    install_requires=[
        "cffi",
        "numpy",
        "pandas",
    ],
    python_requires=">=3.10",
)
