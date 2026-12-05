"""SolarSicht forecast core."""

from .config_model import Inverter, Mppt, Site, load_site, save_site

# Package version used for the Home Assistant MQTT device (``sw_version``) and
# the add-on metadata.  ``importlib.metadata`` is preferred when the package is
# installed; this fallback keeps source checkouts working.
__version__ = "0.10.3"

__all__ = ["Site", "Inverter", "Mppt", "load_site", "save_site", "__version__"]
