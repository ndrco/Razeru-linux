from pathlib import Path

__all__ = ["__version__"]
__version__ = "0.5.0"

# Wheels bundle the resources inside the package. Source installs use the checkout.
RESOURCE_ROOT = Path(__file__).resolve().parent
if not (RESOURCE_ROOT / "examples" / "config.toml").is_file():
    RESOURCE_ROOT = RESOURCE_ROOT.parent
