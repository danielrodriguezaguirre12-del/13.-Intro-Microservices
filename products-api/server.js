const http = require('node:http');
const { DatabaseSync } = require('node:sqlite');
const { randomInt } = require('node:crypto');
const backend = process.env.DB_BACKEND || 'sqlite';
const TableName = process.env.TABLE_NAME;
let db, doc, sdk;
if (backend === 'sqlite') {
  db = new DatabaseSync(process.env.DB_PATH || '/data/products.db');
  db.exec("CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, description TEXT DEFAULT '', price REAL DEFAULT 0, stock INTEGER DEFAULT 0)");
} else if (backend === 'dynamodb' && TableName) {
  sdk = require('@aws-sdk/lib-dynamodb');
  doc = sdk.DynamoDBDocumentClient.from(new (require('@aws-sdk/client-dynamodb').DynamoDBClient)({}));
} else throw Error('Revisar DB_BACKEND y TABLE_NAME');

async function list() {
  if (db) return db.prepare('SELECT * FROM products').all();
  const result = [];
  let ExclusiveStartKey;
  do {
    const page = await doc.send(new sdk.ScanCommand({TableName, ConsistentRead:true, ExclusiveStartKey}));
    result.push(...page.Items.map(x => ({...x, id:Number(x.id)})));
    ExclusiveStartKey = page.LastEvaluatedKey;
  } while (ExclusiveStartKey);
  return result;
}
async function find(id) {
  if (db) return db.prepare('SELECT * FROM products WHERE id=?').get(id);
  const {Item} = await doc.send(new sdk.GetCommand({TableName, Key:{id}, ConsistentRead:true}));
  return Item && {...Item, id:Number(id)};
}
async function save(id, p) {
  if (doc) {
    const key = id || String(randomInt(1, 2**47));
    await doc.send(new sdk.PutCommand({TableName, Item:{...p,id:key},
      ConditionExpression:id ? 'attribute_exists(id)' : 'attribute_not_exists(id)'}));
    return {...p,id:Number(key)};
  }
  const args = [p.name,p.description,p.price,p.stock];
  if (id) db.prepare('UPDATE products SET name=?,description=?,price=?,stock=? WHERE id=?').run(...args,id);
  else id = db.prepare('INSERT INTO products(name,description,price,stock) VALUES(?,?,?,?)').run(...args).lastInsertRowid;
  return find(id);
}
http.createServer(async (req,res) => {
  function send(status,data) {
    console.log(req.method,req.url.split('?')[0],status);
    res.writeHead(status, {'Content-Type':'application/json'});
    res.end(JSON.stringify(data));
  }
  try {
    const path = req.url.split('?')[0];
    if (path === '/health') return send(200,{estado:'ok',servicio:'products-api',db:backend});
    const match = path.match(/^\/products(?:\/(\d+))?$/);
    if (!match) return send(404,{error:'ruta no encontrada'});
    const id = match[1], current = id && await find(id);
    if (id && !current) return send(404,{error:'producto no encontrado'});
    if (req.method === 'GET') return send(200,id ? current : await list());
    if (id && req.method === 'DELETE') {
      if (db) db.prepare('DELETE FROM products WHERE id=?').run(id);
      else await doc.send(new sdk.DeleteCommand({TableName,Key:{id}}));
      return send(200,{eliminado:Number(id)});
    }
    if (req.method !== (id ? 'PUT' : 'POST')) return send(405,{error:'método no permitido'});
    let raw = '';
    req.setEncoding('utf8');
    for await (const chunk of req) {
      raw += chunk;
      if (raw.length > 65536) return send(413,{error:'contenido demasiado grande'});
    }
    const body = JSON.parse(raw);
    if (!body || typeof body !== 'object' || Array.isArray(body)) return send(400,{error:'JSON inválido'});
    const {name,description='',price=0,stock=0} = {...current,...body};
    if (typeof name !== 'string' || !name.trim() || typeof description !== 'string' ||
        !Number.isFinite(price) || price < 0 || !Number.isSafeInteger(stock) || stock < 0)
      return send(400,{error:'producto inválido'});
    return send(id ? 200 : 201,await save(id,{name,description,price,stock}));
  } catch (err) {
    if (err instanceof SyntaxError) return send(400,{error:'JSON inválido'});
    console.error(err.name);
    send(500,{error:'error de almacenamiento'});
  }
}).listen(8003,()=>console.log('products-api',backend));
