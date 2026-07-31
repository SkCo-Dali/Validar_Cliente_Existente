"""Punto de entrada del modelo de programación v2 de Azure Functions.

Registra manualmente un HTTP trigger catch-all (`{*route}`, sin slash inicial)
y delega en la app FastAPI vía AsgiMiddleware. Se hace manual —en vez de
`AsgiFunctionApp`— porque esa clase registra la ruta como `/{*route}` y, al
combinarse con el routePrefix `api`, produce `api//{*route}` (doble slash) que
el enrutador del host rechaza.

El host reenvía a FastAPI el path completo, incluyendo el prefijo `api`
(p.ej. `/api/validar_clientes`), por eso las rutas de FastAPI se montan bajo
`/api` (ver app/main.py). Autenticación por function key (?code=...):

    POST https://<app>.azurewebsites.net/api/validar_clientes?code=<key>
    GET  https://<app>.azurewebsites.net/api/health?code=<key>
    POST https://<app>.azurewebsites.net/api/warmup?code=<key>
"""

import azure.functions as func

from app.main import app as fastapi_app

app = func.FunctionApp()
_asgi = func.AsgiMiddleware(fastapi_app)


@app.function_name(name="http_app_func")
@app.route(
    route="{*route}",
    auth_level=func.AuthLevel.FUNCTION,
    methods=[func.HttpMethod.GET, func.HttpMethod.POST],
)
async def http_app_func(
    req: func.HttpRequest, context: func.Context
) -> func.HttpResponse:
    return await _asgi.handle_async(req, context)
