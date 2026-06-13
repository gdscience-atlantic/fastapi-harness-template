"""Ensure all ORM models are imported before any test in this package.

MlModel.prediction_batches relationship references PredictionBatch via lazy
string resolution. SQLAlchemy resolves the string at mapper configure time,
which happens the first time MlModel() is instantiated. If PredictionBatch
has not been imported yet, the resolution fails with a KeyError.
"""

import src.auth.models
import src.predictions.models
import src.training.models  # noqa: F401
