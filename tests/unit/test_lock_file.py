"""The lock file must give Linux (the Docker image) a torchvision built for the same torch.

The first Docker build took CPU-only torch but PyPI torchvision, and EasyOCR then failed with
"operator torchvision::nms does not exist" on every text field.
"""

import tomllib
from pathlib import Path

LOCK = Path(__file__).resolve().parents[2] / "uv.lock"
CPU_INDEX = "https://download.pytorch.org/whl/cpu"


def _linux_package(name: str) -> dict:
    packages = tomllib.loads(LOCK.read_text(encoding="utf-8"))["package"]
    found = [p for p in packages if p["name"] == name]
    if len(found) == 1:
        return found[0]
    linux = [p for p in found if any("sys_platform == 'linux'" in m for m in p.get("resolution-markers", []))]
    assert len(linux) == 1, f"expected one Linux entry for {name}, found {len(linux)}"
    return linux[0]


def test_linux_torch_and_torchvision_come_from_the_cpu_index():
    for name in ("torch", "torchvision"):
        package = _linux_package(name)
        assert package["source"].get("registry") == CPU_INDEX, f"{name} for Linux is not the CPU build"
        assert package["version"].endswith("+cpu"), f"{name} {package['version']} is not a +cpu build"


def test_lock_has_no_cuda_packages():
    packages = tomllib.loads(LOCK.read_text(encoding="utf-8"))["package"]
    cuda = sorted(p["name"] for p in packages if p["name"].startswith("nvidia-") or p["name"] == "triton")
    assert cuda == []
