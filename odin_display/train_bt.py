"""Train BT V1 offline; preserve HI and do not activate BT in the interface."""
from .neural_contract import BT_SPEC
from .neural_training import main as train_main


def main(argv=None):
    return train_main(argv, spec=BT_SPEC, skip_originals=True, require_goal=True)


if __name__ == "__main__":
    raise SystemExit(main())
