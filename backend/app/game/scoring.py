from ..settings import MAMOOLI_POINTS, MAMOOLI_TOP, RAREST_POINTS, TIERS


def points_for(position: int | None, pool_size: int | None) -> int:
    """Points for a correct answer from its place among the question's answers (1 = most famous) and how
    many answers have a fame ranking. No place (no Wikipedia article): as rare as it gets."""
    if position is None or not pool_size:
        return RAREST_POINTS
    if position <= MAMOOLI_TOP:
        return MAMOOLI_POINTS
    share = position / pool_size
    return next((points for up_to, points in TIERS if share <= up_to), RAREST_POINTS)
