#!/bin/sh
cd "$(dirname "$0")" || exit 1
zontan build commonmark.zt -o commonmark
