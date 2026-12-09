"""Immutable contracts for independent four-class display specialists."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ExpertSpec:
    target_folder: str
    classes: tuple[str, ...]
    architecture: str
    report_schema: str
    output_dir: str
    model_filename: str


HI_SPEC = ExpertSpec("01_OK_HI", ("HI", "OUTRO_OK", "DEFEITO", "OFF"),
                     "HiExpertV2", "odin-hi-expert-v2", "reports/hi_v2", "hi_expert.pt")
BT_SPEC = ExpertSpec("01_OK_BT", ("BLUETOOTH", "OUTRO_OK", "DEFEITO", "OFF"),
                     "BtExpertV1", "odin-bt-expert-v1", "reports/bt_v1", "bt_expert.pt")

USB_SPEC = ExpertSpec("01_OK_USB", ("USB", "OUTRO_OK", "DEFEITO", "OFF"),
                      "UsbExpertV1", "odin-usb-expert-v1", "reports/usb_v2", "usb_expert.pt")

FM_SPEC = ExpertSpec("01_OK_FM", ("FM", "OUTRO_OK", "DEFEITO", "OFF"),
                     "FmExpertV1", "odin-fm-expert-v1", "reports/fm_v1", "fm_expert.pt")

AUX_SPEC = ExpertSpec("01_OK_AUX", ("AUX", "OUTRO_OK", "DEFEITO", "OFF"),
                      "AuxExpertV1", "odin-aux-expert-v1", "reports/aux_v1", "aux_expert.pt")

# Existing HI runtime and reports retain their exact contract.
CLASSES = HI_SPEC.classes
ARCHITECTURE = HI_SPEC.architecture
DISPLAY_THRESHOLD = .90
