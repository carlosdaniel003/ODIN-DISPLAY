"""Train USB V1 offline without changing the active HI → BT sequence."""
from .neural_contract import USB_SPEC
from .neural_training import main as train_main


def main(argv=None):
    return train_main(argv, spec=USB_SPEC, skip_originals=True, require_goal=True)


if __name__ == "__main__":
    raise SystemExit(main())
