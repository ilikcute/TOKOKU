import os
import sys
import gc
import pytest

try:
    import tkinter as tk
except ImportError:
    tk = None

@pytest.fixture(autouse=True)
def clean_memory_and_gc():
    yield
    gc.collect()
