#! /bin/bash
set -xe


make 


LIB="build"

if [ "$#" -lt 1 ]; then
    echo "Usage: ./run.sh file1.c [file2.c ...] [optional_flags]"
    exit 1
fi


LAST_ARG="${@: -1}"
EXE_NAME=$LIB/$(basename "$LAST_ARG" .c)


gcc "$@" -o "$EXE_NAME" -Wall -Wextra  -L$LIB -ltck -lm 

LD_LIBRARY_PATH=$LIB  ./$EXE_NAME
