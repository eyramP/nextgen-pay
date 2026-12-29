from fastapi import HTTPException


def api_error(
    status_code: int,
    message: str,
    action: str = "",
    headers: dict[str, str] | None = None,
) -> HTTPException:
    """Every error the API returns has the same shape, so the web app can show it"""
    return HTTPException(
        status_code=status_code,
        detail={"status": "error", "message": message, "action": action},
        headers=headers,
    )
