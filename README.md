# Cuatro microservicios en ECS con Fargate

Daniel Rodríguez · Universidad Internacional del Ecuador

La rama `integrador-ecs` amplía las cuatro APIs de la actividad anterior. Cada contenedor utiliza `DB_BACKEND=sqlite` y un volumen en local. En Fargate recibe `DB_BACKEND=dynamodb`, `AWS_REGION` y el nombre físico de su tabla en `TABLE_NAME`. El código de cada API comparte sus rutas HTTP entre ambos entornos.

| Servicio | Puerto | Operaciones | Volumen | Tabla lógica |
|---|---:|---|---|---|
| Users · Python | 8000 | GET y POST /users, GET, PUT y DELETE /users/{id} | users-data | UsersTable |
| Auth · Java | 8001 | POST /register, POST /login, GET /logins | auth-data | AuthTable |
| Orders · Go | 8002 | GET y POST /orders, GET, PUT y DELETE /orders/{id} | orders-data | OrdersTable |
| Products · JavaScript | 8003 | GET y POST /products, GET, PUT y DELETE /products/{id} | products-data | ProductsTable |

Cada API devuelve JSON y ofrece GET /health. Auth registra sus propias cuentas. Crear un perfil en Users no crea credenciales de acceso en Auth. Se retiró el administrador de prueba con contraseña fija. Para probar Auth usa un nombre nuevo y una contraseña ficticia de al menos ocho caracteres. Las credenciales antiguas en texto plano no se migran.

## Ejecución local

En Windows abre Docker Desktop en modo Linux y una terminal PowerShell con Python 3.10 o superior y Git. En Linux usa python3 si tu instalación lo requiere.

```sh
git clone -b integrador-ecs https://github.com/danielrodriguezaguirre12-del/13.-Intro-Microservices.git
cd 13.-Intro-Microservices
docker compose up -d --build
docker compose ps
python verify.py --recreate
docker compose logs --tail 10
docker compose down
```

La prueba crea datos ficticios, comprueba el rechazo de un correo duplicado, registra un usuario de Auth, comprueba un ingreso válido y uno inválido y actualiza los tres recursos CRUD. Después recrea los contenedores, verifica los mismos registros por ID, comprueba el historial de Auth y elimina los tres registros CRUD. La cuenta de prueba y su historial permanecen. `docker compose down` conserva los volúmenes. La opción `-v` los elimina. El archivo test.ps1 automatiza la construcción y la prueba local.

Ejemplos para crear registros con POST y Content-Type application/json

| Ruta | Cuerpo |
|---|---|
| /users | `{"name":"Ana","email":"ana@example.org","password":"ejemplo-local"}` |
| /register y /login | `{"username":"ana_demo","password":"ejemplo-local"}` |
| /orders | `{"customer":"Ana","product":"Teclado","quantity":2,"total":50}` |
| /products | `{"name":"Teclado","price":25,"stock":8}` |

En Orders se actualiza el estado con PUT y `{"status":"enviado"}`. Para probar Users en el navegador abre http://127.0.0.1:8000/users.

## AWS y eliminación de recursos

La demostración genera cargos mientras existan recursos. Usa datos ficticios y una sesión temporal de AWS ya autorizada. El laboratorio usa HTTP, direcciones públicas cambiantes y una lista de acceso de una sola IPv4. Los CRUD y el historial no exigen sesión. No usar en producción ni con contraseñas reales.

Se necesita Docker con motor activo, Python, AWS CLI v2 y un perfil AWS con permisos para CloudFormation, ECR, ECS, VPC, logs, DynamoDB, creación y asignación de roles y simulación de políticas IAM. Una cuenta académica que limite la creación de roles puede impedir el despliegue. El primer uso de ECS puede requerir crear su rol vinculado al servicio. No guardes credenciales ni archivos de perfiles en Git. Usa un perfil existente, por ejemplo con AWS_PROFILE. Si utiliza IAM Identity Center inicia tu sesión con aws sso login.

1. Comprueba la cuenta y la región. Sustituye TU_IPV4 por la IPv4 pública del equipo que hará las peticiones, sin /32. Usa la misma región para todos los comandos. La predeterminada es us-east-1.
2. Ejecuta los comandos de preparación, despliegue y prueba. Si solo quieres inspeccionar el diseño, python infra.py genera una vista previa sin crear recursos.
3. Guarda las evidencias antes de eliminar la pila. Si falla la creación, revisa los eventos en CloudFormation. Si la pila existe, ejecuta down también después de un fallo. No repitas up sobre una pila existente.

```sh
python -m pip install "boto3>=1.35,<2"
aws sts get-caller-identity
python deploy.py up --ip TU_IPV4
python deploy.py status
python deploy.py test
```

El script construye las imágenes Linux amd64, crea los cuatro repositorios ECR, inicia sesión de Docker con autorización temporal, sube las imágenes con una etiqueta nueva y comprueba los digests. Una actualización de la pila uide-integrador-ecs crea la VPC, una subred pública, una ruta a Internet, cuatro grupos de seguridad, el clúster, cuatro definiciones y cuatro servicios Fargate de una tarea cada uno. Cada tarea dispone de 0,25 vCPU y 512 MiB. El rol de ejecución permite descargar imágenes y escribir logs. Cada rol de tarea limita las acciones de datos al ARN de una tabla.

Las tablas bajo demanda tienen clave de partición id de tipo String. CloudFormation genera nombres físicos únicos. Users guarda un registro de usuario y una reserva de correo por transacción. Auth separa los registros con los prefijos user# y log#. Orders almacena el pedido como JSON en payload. Products conserva atributos individuales. No se transfieren datos de SQLite a AWS automáticamente.

El comando test comprueba cada servicio y dirección, ejecuta el CRUD, consulta las claves directamente en DynamoDB, simula permisos para las cuatro tablas y consulta CloudWatch. Fuerza el reemplazo de las cuatro tareas, espera estabilidad, vuelve a descubrir las direcciones y compara datos e identificadores. Las operaciones de simulación verifican las políticas de identidad y complementan las operaciones de datos reales.

**Limpieza**. Este comando elimina la pila de la demostración, incluidas tablas, imágenes y registros. Espera a que termine y revisa en CloudFormation el estado DELETE_COMPLETE. Si hay DELETE_FAILED, consulta el evento y resuelve el recurso indicado.

```sh
python deploy.py down
```

## Secuencia para grabar la entrega

1. Graba la consola con docker compose ps y verify.py --recreate. Enseña el ID antes y después.
2. Muestra la subida y los cuatro digests de ECR. En ECS muestra las cuatro tareas RUNNING y el tipo FARGATE.
3. Abre una definición de tarea, sus variables y su rol. Muestra las tablas y una consulta por id sin mostrar credenciales ni hashes.
4. Ejecuta deploy.py test. Compara los identificadores de tarea y los registros antes y después del reemplazo. Abre CloudWatch Logs.
5. Guarda el video y ejecuta la limpieza. No muestres el inicio de sesión, códigos, tokens o datos privados.

## Referencias

- [DynamoDB](https://aws.amazon.com/dynamodb/)
- [Redes de Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html)
- [Roles de tarea](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task-iam-roles.html)
- [Tutorial de Joan Amengual indicado en la actividad](https://www.youtube.com/watch?v=iZC_8Jo2P70&t=1903s)
