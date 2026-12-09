"""Compatible entry point for active HI; shared training engine."""
from .neural_training import main, train


if __name__ == "__main__":
    raise SystemExit(main())
