# Microservicios multilenguaje con SQLite y Docker

Cuatro APIs REST independientes. Cada una tiene su propia base SQLite guardada en su propio volumen de Docker.

| API | Lenguaje | Puerto | Base de datos | Volumen |
|---|---|---|---|---|
| Users API | Python (Flask) | 8000 | `users.db` | `users-data` |
| Auth API | Java 21 (HttpServer + sqlite-jdbc) | 8001 | `auth.db` | `auth-data` |
| Orders API | Go 1.23 (net/http + modernc sqlite) | 8002 | `orders.db` | `orders-data` |
| Products API | JavaScript (Node 22, `node:sqlite`) | 8003 | `products.db` | `products-data` |

```
microservicios/
├── docker-compose.yml
├── test.ps1                 # prueba todas las APIs
├── users-api/    app.py, requirements.txt, Dockerfile
├── auth-api/     src/main/java/auth/Main.java, pom.xml, Dockerfile
├── orders-api/   main.go, go.mod, Dockerfile
└── products-api/ server.js, package.json, Dockerfile
```

Cada API crea sus tablas al arrancar (`CREATE TABLE IF NOT EXISTS`) dentro de `/data`, y ese directorio está montado en el volumen de ese servicio.

## Ejecutar

Requisito: Docker Desktop encendido.

```bash
docker compose up -d --build   # construir y levantar los 4 servicios
docker compose ps              # estado de los contenedores
docker compose logs -f         # logs de todos (o: docker compose logs auth-api)
docker compose stop            # detener
docker compose start           # volver a iniciar
docker compose down            # eliminar contenedores (los volumenes y los datos se conservan)
docker compose down -v         # eliminar tambien los volumenes (borra los datos)
```

## Endpoints

### Users API — http://localhost:8000
| Método | Ruta | Body |
|---|---|---|
| GET | `/health` | |
| POST | `/users` | `{"name","email","password"}` |
| GET | `/users` | |
| GET | `/users/{id}` | |
| PUT | `/users/{id}` | `{"name"?, "email"?, "password"?}` |
| DELETE | `/users/{id}` | |

### Auth API — http://localhost:8001
Usuario precargado: `admin` / `admin123`.
| Método | Ruta | Body |
|---|---|---|
| GET | `/health` | |
| POST | `/login` | `{"username","password"}` → 200 `{"valid":true}` o 401 `{"valid":false}` |
| GET | `/logins` | historial de intentos de login (guardados en `auth.db`) |

### Orders API — http://localhost:8002
| Método | Ruta | Body |
|---|---|---|
| GET | `/health` | |
| POST | `/orders` | `{"customer","product","quantity","total"}` |
| GET | `/orders` | |
| GET | `/orders/{id}` | |
| PUT | `/orders/{id}` | `{"status":"enviado"}` |
| DELETE | `/orders/{id}` | |

### Products API — http://localhost:8003
| Método | Ruta | Body |
|---|---|---|
| GET | `/health` | |
| POST | `/products` | `{"name","description","price","stock"}` |
| GET | `/products` | |
| GET | `/products/{id}` | |
| PUT | `/products/{id}` | cualquier campo |
| DELETE | `/products/{id}` | |

## Probar

PowerShell (Windows):
```powershell
powershell -ExecutionPolicy Bypass -File test.ps1
```

curl:
```bash
curl -X POST localhost:8000/users -H "Content-Type: application/json" -d '{"name":"Ana","email":"ana@mail.com","password":"1234"}'
curl -X POST localhost:8001/login -H "Content-Type: application/json" -d '{"username":"admin","password":"admin123"}'
curl -X POST localhost:8002/orders -H "Content-Type: application/json" -d '{"customer":"Ana","product":"Laptop","quantity":1,"total":1200}'
curl -X POST localhost:8003/products -H "Content-Type: application/json" -d '{"name":"Mouse","price":25.5,"stock":10}'
```

## Demostrar la persistencia

```bash
curl localhost:8003/products          # hay datos
docker compose down                   # se eliminan los contenedores
docker compose up -d                  # se crean contenedores nuevos
curl localhost:8003/products          # los datos siguen ahí (estan en el volumen)
docker volume ls                      # microservicios_users-data, _auth-data, _orders-data, _products-data
docker compose exec users-api ls -l /data   # cada contenedor solo ve su propio .db
```
