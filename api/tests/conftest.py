import os

# The shipped discovery snapshot is old by design in a checkout; the freshness
# guard has its own test, so the suite sizes trades regardless of file age.
os.environ.setdefault("MAX_PRICE_AGE_MINUTES", "0")
