# SPDX-License-Identifier: Apache-2.0
import os

from setuptools import setup
from torch.utils.cpp_extension import BuildExtension, CUDAExtension

# torch selects the architectures of visible GPUs by default. For builds
# without a GPU, set TORCH_CUDA_ARCH_LIST explicitly for the deployment target.
#
# Accelerator profile: same spelling/values as the tutti CMake build, so the
# extension is compiled with the matching TUTTI_USE_<PROFILE>=1 macro.
#   TUTTI_ACCELERATOR   CUDA (default) | MUSA | MACA
# When the variable is unset, TUTTI_BUILD_DIR/CMakeCache.txt is probed (the
# same source csrc/python/setup.py uses); otherwise CUDA is assumed.

ACCELERATOR_PROFILES = ("CUDA", "MUSA", "MACA")


def read_version():
    """版本唯一来源：仓库根 VERSION（与 CMake / 其余 Python 包共用）。"""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "..", "..", "VERSION")) as f:
        return f.read().strip()


def cmake_cache_value(build_dir, name):
    """Read one entry from an existing tutti CMakeCache.txt (may be absent)."""
    cache = os.path.join(build_dir, "CMakeCache.txt")
    if not os.path.exists(cache):
        return None
    prefix = name + ":"
    with open(cache) as f:
        for line in f:
            if line.startswith(prefix):
                return line.split("=", 1)[1].strip()
    return None


def resolve_accelerator_profile():
    profile = os.environ.get("TUTTI_ACCELERATOR", "").upper()
    build_dir = os.environ.get("TUTTI_BUILD_DIR")
    if not profile and build_dir:
        profile = (cmake_cache_value(build_dir, "TUTTI_ACCELERATOR") or "").upper()
    if not profile:
        return "CUDA"
    if profile not in ACCELERATOR_PROFILES:
        raise SystemExit(
            "unsupported TUTTI_ACCELERATOR: %r (expected one of: %s)"
            % (profile, ", ".join(ACCELERATOR_PROFILES))
        )
    return profile


ACCELERATOR_PROFILE = resolve_accelerator_profile()
# mem_kernels.cu switches vendor fp8 headers on TUTTI_USE_<PROFILE>; this must
# be passed to both the host (cxx) and device (nvcc) compilers.
ACCEL_DEFINES = ["-DTUTTI_USE_%s=1" % ACCELERATOR_PROFILE]

ACCEL_COMPILE_FLAGS = []
include_dirs = ["csrc"]
library_dirs = []
if ACCELERATOR_PROFILE == "MACA":
    # maca_fp8.h and the mc* runtime headers live in the MACA SDK, not in the
    # CUDA toolkit that torch_maca replaces.
    MACA_ROOT = os.environ.get("MACA_HOME", "/opt/maca")
    MACA_INCLUDE_DIRS = [
        os.path.join(MACA_ROOT, sub)
        for sub in ("include", "include/mcr", "include/mctx", "include/common")
    ]
    MACA_LIB_DIR = os.path.join(
        MACA_ROOT, "lib64" if os.path.isdir(os.path.join(MACA_ROOT, "lib64")) else "lib"
    )
    include_dirs += MACA_INCLUDE_DIRS
    library_dirs.append(MACA_LIB_DIR)
    ACCEL_COMPILE_FLAGS +=  [
        "-U__CUDA_NO_HALF_OPERATORS__",
    ]

setup(
    name="tutti-kv-transfer",
    version=read_version(),
    description=(
        "gather/scatter CUDA kernels for the Tutti vLLM connector "
        "(single_layer_kv_transfer ported from LMCache, Apache-2.0)"
    ),
    packages=["tutti_kv_transfer"],
    ext_modules=[
        CUDAExtension(
            "tutti_kv_transfer._native",
            sources=["src/mem_kernels.cu"],
            include_dirs=include_dirs,
            library_dirs=library_dirs,
            extra_compile_args={
                "cxx": ["-O3"] + ACCEL_DEFINES,
                "nvcc": ["-O3"] + ACCEL_DEFINES + ACCEL_COMPILE_FLAGS,
            },
        )
    ],
    cmdclass={"build_ext": BuildExtension},
    python_requires=">=3.10",
)
