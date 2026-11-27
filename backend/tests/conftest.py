import os

# Valeurs minimales pour instancier la configuration pendant les tests.
os.environ.setdefault("JWT_SECRET", "test-secret-" + "x" * 32)
os.environ.setdefault("SUPERADMIN_EMAIL", "admin@test.local")
os.environ.setdefault("SUPERADMIN_PASSWORD", "test-password")
