"""Ensure all ORM models are imported before any test in this package."""

import src.auth.models
import src.customers.models
import src.predictions.models
import src.training.models  # noqa: F401
