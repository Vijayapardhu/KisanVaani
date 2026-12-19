# Correction to the team guide and pitch deck

The damage classifier uses local MobileNetV2. Disregard older OpenAI vision, heuristic fallback and 11/12 statements. Run python scripts/model_report.py to identify the checkpoint. Root metrics match the shipped weights (39 training, 12 test, 12 correct). Backend metrics describe other weights (39 training, 12 test, 10 correct). Neither establishes field accuracy.
