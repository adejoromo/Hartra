"""Owner-approved demo settings. These are Hartra settings, not tax figures.

See docs/scope.md. The receipt limit is Hartra's own reminder threshold: none of the source
texts states a receipt rule (rule 12 is a gap), so it must not be shown as a legal requirement.
"""
RECEIPT_LIMIT_KOBO = 100_000 * 100  # N100,000, owner-approved demo setting
TURNOVER_TARGET_KOBO = 72_900_000 * 100  # N72,900,000, simulated demo figure (docs/scope.md)
FIXED_ASSETS_KOBO = 6_500_000 * 100  # N6,500,000, simulated: ovens, a mixer and display units
