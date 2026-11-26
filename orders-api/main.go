package main

import (
	"database/sql"
	"encoding/json"
	"log"
	"net/http"
	"os"
	"strconv"

	_ "modernc.org/sqlite"
)

type Order struct {
	ID        int64   `json:"id"`
	Customer  string  `json:"customer"`
	Product   string  `json:"product"`
	Quantity  int     `json:"quantity"`
	Total     float64 `json:"total"`
	Status    string  `json:"status"`
	CreatedAt string  `json:"created_at"`
}

var db *sql.DB

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	json.NewEncoder(w).Encode(v)
}

func findOrder(id string) (*Order, error) {
	var o Order
	err := db.QueryRow("SELECT id, customer, product, quantity, total, status, created_at FROM orders WHERE id=?", id).
		Scan(&o.ID, &o.Customer, &o.Product, &o.Quantity, &o.Total, &o.Status, &o.CreatedAt)
	if err != nil {
		return nil, err
	}
	return &o, nil
}

func main() {
	path := os.Getenv("DB_PATH")
	if path == "" {
		path = "/data/orders.db"
	}
	var err error
	if db, err = sql.Open("sqlite", path); err != nil {
		log.Fatal(err)
	}
	if _, err = db.Exec(`CREATE TABLE IF NOT EXISTS orders (
		id INTEGER PRIMARY KEY AUTOINCREMENT,
		customer TEXT NOT NULL,
		product TEXT NOT NULL,
		quantity INTEGER NOT NULL DEFAULT 1,
		total REAL NOT NULL DEFAULT 0,
		status TEXT NOT NULL DEFAULT 'pendiente',
		created_at TEXT DEFAULT CURRENT_TIMESTAMP)`); err != nil {
		log.Fatal(err)
	}

	http.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, 200, map[string]string{"estado": "ok", "servicio": "orders-api"})
	})

	http.HandleFunc("GET /orders", func(w http.ResponseWriter, r *http.Request) {
		rows, err := db.Query("SELECT id, customer, product, quantity, total, status, created_at FROM orders")
		if err != nil {
			writeJSON(w, 500, map[string]string{"error": "error de base de datos"})
			return
		}
		defer rows.Close()
		orders := []Order{}
		for rows.Next() {
			var o Order
			rows.Scan(&o.ID, &o.Customer, &o.Product, &o.Quantity, &o.Total, &o.Status, &o.CreatedAt)
			orders = append(orders, o)
		}
		writeJSON(w, 200, orders)
	})

	http.HandleFunc("GET /orders/{id}", func(w http.ResponseWriter, r *http.Request) {
		o, err := findOrder(r.PathValue("id"))
		if err != nil {
			writeJSON(w, 404, map[string]string{"error": "orden no encontrada"})
			return
		}
		writeJSON(w, 200, o)
	})

	http.HandleFunc("POST /orders", func(w http.ResponseWriter, r *http.Request) {
		var o Order
		if err := json.NewDecoder(r.Body).Decode(&o); err != nil || o.Customer == "" || o.Product == "" {
			writeJSON(w, 400, map[string]string{"error": "se requieren customer y product"})
			return
		}
		if o.Quantity == 0 {
			o.Quantity = 1
		}
		if o.Status == "" {
			o.Status = "pendiente"
		}
		res, err := db.Exec("INSERT INTO orders (customer, product, quantity, total, status) VALUES (?,?,?,?,?)",
			o.Customer, o.Product, o.Quantity, o.Total, o.Status)
		if err != nil {
			writeJSON(w, 500, map[string]string{"error": "error de base de datos"})
			return
		}
		id, _ := res.LastInsertId()
		created, _ := findOrder(strconv.FormatInt(id, 10))
		writeJSON(w, 201, created)
	})

	http.HandleFunc("PUT /orders/{id}", func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Status string `json:"status"`
		}
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body.Status == "" {
			writeJSON(w, 400, map[string]string{"error": "se requiere status"})
			return
		}
		res, _ := db.Exec("UPDATE orders SET status=? WHERE id=?", body.Status, r.PathValue("id"))
		if n, _ := res.RowsAffected(); n == 0 {
			writeJSON(w, 404, map[string]string{"error": "orden no encontrada"})
			return
		}
		o, _ := findOrder(r.PathValue("id"))
		writeJSON(w, 200, o)
	})

	http.HandleFunc("DELETE /orders/{id}", func(w http.ResponseWriter, r *http.Request) {
		res, _ := db.Exec("DELETE FROM orders WHERE id=?", r.PathValue("id"))
		if n, _ := res.RowsAffected(); n == 0 {
			writeJSON(w, 404, map[string]string{"error": "orden no encontrada"})
			return
		}
		writeJSON(w, 200, map[string]string{"eliminado": r.PathValue("id"), "mensaje": "orden eliminada"})
	})

	http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, 404, map[string]string{"error": "ruta no encontrada"})
	})

	log.Println("orders-api escuchando en el puerto 8002")
	log.Fatal(http.ListenAndServe(":8002", nil))
}
