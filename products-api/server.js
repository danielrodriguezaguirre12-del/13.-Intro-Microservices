// Products API: Node.js puro (http + node:sqlite integrado), sin dependencias externas.
const http = require('node:http');
const { DatabaseSync } = require('node:sqlite');

const db = new DatabaseSync(process.env.DB_PATH || '/data/products.db');
db.exec(`CREATE TABLE IF NOT EXISTS products (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  description TEXT DEFAULT '',
  price REAL NOT NULL DEFAULT 0,
  stock INTEGER NOT NULL DEFAULT 0)`);

const find = (id) => db.prepare('SELECT * FROM products WHERE id = ?').get(id);

const send = (res, status, data) => {
  res.writeHead(status, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify(data));
};

const readBody = (req) => new Promise((resolve) => {
  let raw = '';
  req.on('data', (c) => (raw += c));
  req.on('end', () => { try { resolve(JSON.parse(raw || '{}')); } catch { resolve(null); } });
});

http.createServer(async (req, res) => {
  const [, resource, id] = req.url.split('?')[0].split('/');

  if (resource === 'health') return send(res, 200, { estado: 'ok', servicio: 'products-api' });
  if (resource !== 'products') return send(res, 404, { error: 'ruta no encontrada' });

  if (!id && req.method === 'GET') return send(res, 200, db.prepare('SELECT * FROM products').all());

  if (!id && req.method === 'POST') {
    const b = await readBody(req);
    if (!b || !b.name) return send(res, 400, { error: 'se requiere name' });
    const r = db.prepare('INSERT INTO products (name, description, price, stock) VALUES (?, ?, ?, ?)')
      .run(b.name, b.description || '', b.price || 0, b.stock || 0);
    return send(res, 201, find(r.lastInsertRowid));
  }

  if (id) {
    const current = find(id);
    if (!current) return send(res, 404, { error: 'producto no encontrado' });

    if (req.method === 'GET') return send(res, 200, current);

    if (req.method === 'PUT') {
      const b = await readBody(req);
      if (!b) return send(res, 400, { error: 'JSON invalido' });
      const p = { ...current, ...b };
      db.prepare('UPDATE products SET name = ?, description = ?, price = ?, stock = ? WHERE id = ?')
        .run(p.name, p.description, p.price, p.stock, id);
      return send(res, 200, find(id));
    }

    if (req.method === 'DELETE') {
      db.prepare('DELETE FROM products WHERE id = ?').run(id);
      return send(res, 200, { eliminado: Number(id), mensaje: 'producto eliminado' });
    }
  }

  send(res, 405, { error: 'metodo no permitido' });
}).listen(8003, () => console.log('products-api escuchando en el puerto 8003'));
