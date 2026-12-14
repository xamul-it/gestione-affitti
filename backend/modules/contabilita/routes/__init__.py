def get_routers():
    from .conti import router as conti_router
    from .movimenti import router as movimenti_router
    from .partite import router as partite_router
    from .voci import router as voci_router
    return [voci_router, conti_router, partite_router, movimenti_router]
