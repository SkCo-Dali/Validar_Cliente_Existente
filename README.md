# fn-validar-cliente

Azure Function (Python + FastAPI) que recibe una lista de documentos y valida,
contra el parquet de la **base madre de clientes**, si cada
`(TipoDocum, NroDocum)` es o no cliente de Skandia.

Modelo de programación **v2 de Azure Functions** con `AsgiFunctionApp`: FastAPI
se expone bajo `/api/{*route}` con autenticación por **function key** (`?code=...`),
igual que el ejemplo `fn-embargos-sac`.

## Endpoints

| Método | Ruta | Descripción |
|--------|------|-------------|
| POST | `/api/validar_clientes?code=<key>` | Valida la lista de documentos. |
| GET  | `/api/health?code=<key>` | Estado del servicio e índice (no fuerza carga). |
| POST | `/api/warmup?code=<key>` | Fuerza carga/refresco del índice (precalentar). |

### Entrada (`POST /api/validar_clientes`)

```json
{
  "documentos": [
    { "NroDocum": "3456734", "TipoDocum": "C" },
    { "NroDocum": "987654321", "TipoDocum": "C" },
    { "NroDocum": "555555555", "TipoDocum": "E" }
  ]
}
```

### Salida

```json
[
  { "NroDocum": "3456734",  "TipoDocum": "C", "es_cliente": true },
  { "NroDocum": "987654321","TipoDocum": "C", "es_cliente": false },
  { "NroDocum": "555555555","TipoDocum": "E", "es_cliente": false }
]
```

- Se preservan **orden y duplicados** exactamente como llegan.
- `NroDocum` se devuelve tal como se envió.

## Lógica de matcheo

`es_cliente = true` cuando existe en el parquet una fila con el **par**
`(TipoDocum, NroDocum)`. Normalización aplicada a ambos lados (entrada y parquet):

- `TipoDocum`: `trim` + mayúsculas (`c` == `C`).
- `NroDocum`: `trim`; enteros/floats del parquet se convierten a string
  (`73833451` == `"73833451"`, `12345.0` == `"12345"`).

Si en el JSON `NroDocum` llega como número (sin comillas), se acepta y se trata
como string (`coerce_numbers_to_str`).

## Fuente de datos

Parquet en Azure Storage (solo lectura):

- Storage: `skcolinsightsprdsa`
- Container: `crskcol001`
- Blob: `Silver/DataEngineering/BaseMadre/HistoricoClienteMasReciente/HistoricoClienteMasReciente.parquet`
- Columnas usadas: `TipoDocum`, `NroDocum`

Credenciales: **mismas variables `BLOB_*_HISTORICOCLIENTE` que ya existen en el
`.env` de DaliLM-Backend** (SAS de solo lectura, scope de blob). No se hardcodean.

### Cache en memoria

El parquet se descarga una vez y se indexa en un `set` de claves normalizadas
(lookups O(1)). Se refresca cuando expira `CLIENTES_CACHE_TTL_SECONDS`
(por defecto 6 h). La primera request tras un cold start paga la descarga;
usa `POST /api/warmup` para precalentar.

> **Memoria / plan de hosting:** el índice reside en memoria. Para una base
> madre de varios millones de documentos conviene un plan **Premium (EP1+)** o
> **Dedicated**, no Consumption, para tener memoria estable y evitar recargas
> por reciclado frecuente del proceso.

## Configuración

| Variable | Descripción | Default |
|----------|-------------|---------|
| `BLOB_ACCOUNT_NAME_HISTORICOCLIENTE` | Storage account | — |
| `BLOB_CONTAINER_NAME_HISTORICOCLIENTE` | Container | — |
| `BLOB_PATH_HISTORICOCLIENTE` | Ruta del blob parquet | — |
| `BLOB_SAS_TOKEN_HISTORICOCLIENTE` | SAS de solo lectura | — |
| `CLIENTES_CACHE_TTL_SECONDS` | TTL del índice (seg) | `21600` |
| `BLOB_DOWNLOAD_CONCURRENCY` | Bloques en paralelo al descargar | `4` |

En local se leen de `.env` (ver `.env.example`) o de `local.settings.json`
(ver `local.settings.json.example`). En Azure, de **Application Settings**.

## Correr en local

Requisitos: Python 3.10+, [Azure Functions Core Tools v4](https://learn.microsoft.com/azure/azure-functions/functions-run-local).

```bash
python -m venv .venv && .venv\Scripts\activate   # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy local.settings.json.example local.settings.json   # y pega el SAS
func start
```

Prueba:

```bash
curl -X POST "http://localhost:7071/api/validar_clientes" \
  -H "Content-Type: application/json" \
  -d '{"documentos":[{"NroDocum":"73833451","TipoDocum":"C"}]}'
```

## Test offline (sin tocar el blob)

```bash
python tests/smoke_test.py
```

Construye un parquet sintético, parchea la descarga y valida la normalización
y el matcheo por par en ambos escenarios (NroDocum string e int).

## Deploy

```bash
func azure functionapp publish AzFn-ValidaClienteSac --python --build remote
```

Usar **build remoto** (Oryx en Linux) para que compile los wheels de pandas/pyarrow.

> **Importante (modelo v2 Python):** la app requiere el App Setting
> `AzureWebJobsFeatureFlags=EnableWorkerIndexing`, o el host no indexa la función.

## Recursos desplegados (PRD)

- **Suscripción:** Produccion Data Co
- **Resource Group:** `RG-SkCoAreaSAC-Prd` (eastus2)
- **Function App:** `AzFn-ValidaClienteSac` (Linux, Python 3.11, runtime v4, **plan Consumo Y1**)
- **Storage de la Function:** `stvalidaclientesacprd`
- **Application Insights:** `AzFn-ValidaClienteSac`

### URL de invocación

```
POST https://azfn-validaclientesac.azurewebsites.net/api/validar_clientes?code=<function-key>
GET  https://azfn-validaclientesac.azurewebsites.net/api/health?code=<function-key>
POST https://azfn-validaclientesac.azurewebsites.net/api/warmup?code=<function-key>
```

Obtener la function key (no la pongas en el repo):

```bash
az functionapp keys list --name AzFn-ValidaClienteSac -g RG-SkCoAreaSAC-Prd --query "functionKeys.default" -o tsv
```

La Logic App de Consumo del mismo RG invoca con esa key en `?code=` (o header
`x-functions-key`, recomendado para no dejar el secreto en la URL).

## CI/CD (GitHub Actions)

Repo: `SkCo-Dali/Validar_Cliente_Existente`. El workflow
[.github/workflows/deploy.yml](.github/workflows/deploy.yml) despliega en cada
push a `main` (o manualmente con *Run workflow*).

Autenticación por **OIDC sin secretos de larga vida** (el SCM basic auth está
deshabilitado en la app, por eso no se usa publish profile):

- **Identidad:** User-Assigned Managed Identity `id-gh-validar-cliente` con
  credencial federada para `main` y rol **Contributor** scoped solo a la Function App.
- **Variables del repo** (no son secretos): `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`,
  `AZURE_SUBSCRIPTION_ID`.
- El job hace `azure/login@v2` (OIDC) y luego
  `func azure functionapp publish AzFn-ValidaClienteSac --python --build remote`.

> **Nota OIDC (org SkCo-Dali):** la organización personaliza el *subject claim*
> incluyendo los IDs numéricos de org y repo, con el formato
> `repo:SkCo-Dali@<orgId>/<repo>@<repoId>:ref:refs/heads/main`. La credencial
> federada en Entra debe usar exactamente ese subject, o falla con `AADSTS700213`.
