from ..settings import NO_ARTICLE_POINTS, TIERS


def points_for(rank: float | None) -> int:
    """Points for a correct answer from its fame rank in the question's answers (0 = most famous, 1 = least)."""
    if rank is None:
        return NO_ARTICLE_POINTS
    return next((points for up_to, points in TIERS if rank < up_to), TIERS[-1][1])
