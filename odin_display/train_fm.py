"""Train FM V1 offline without changing the active neural sequence."""
from .neural_contract import FM_SPEC
from .neural_training import main as train_main


def main(argv=None):
    return train_main(argv, spec=FM_SPEC, skip_originals=True, require_goal=True)


if __name__ == "__main__":
    raise SystemExit(main())
