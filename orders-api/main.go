package main

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"github.com/aws/aws-sdk-go-v2/aws"
	"github.com/aws/aws-sdk-go-v2/config"
	"github.com/aws/aws-sdk-go-v2/service/dynamodb"
	"github.com/aws/aws-sdk-go-v2/service/dynamodb/types"
	"log"
	"math/rand/v2"
	_ "modernc.org/sqlite"
	"net/http"
	"os"
	"strconv"
	"time"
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
var client *dynamodb.Client
var table = os.Getenv("TABLE_NAME")
var backend = os.Getenv("DB_BACKEND")

type item = map[string]types.AttributeValue

func str(s string) types.AttributeValue { return &types.AttributeValueMemberS{Value: s} }
func key(id string) item                { return item{"id": str(id)} }
func decode(i item) (Order, error) {
	var o Order
	v, ok := i["payload"].(*types.AttributeValueMemberS)
	if !ok {
		return o, errors.New("payload inválido")
	}
	err := json.Unmarshal([]byte(v.Value), &o)
	return o, err
}

const cols = "id,customer,product,quantity,total,status,created_at"

func scan(row interface{ Scan(...any) error }) (Order, error) {
	var o Order
	err := row.Scan(&o.ID, &o.Customer, &o.Product, &o.Quantity, &o.Total, &o.Status, &o.CreatedAt)
	return o, err
}
func findOrder(ctx context.Context, id string) (Order, error) {
	if db != nil {
		return scan(db.QueryRowContext(ctx, "SELECT "+cols+" FROM orders WHERE id=?", id))
	}
	r, e := client.GetItem(ctx, &dynamodb.GetItemInput{TableName: &table, Key: key(id), ConsistentRead: aws.Bool(true)})
	if e != nil {
		return Order{}, e
	}
	if r.Item == nil {
		return Order{}, sql.ErrNoRows
	}
	return decode(r.Item)
}
func list(ctx context.Context) ([]Order, error) {
	out := []Order{}
	if db != nil {
		rows, e := db.QueryContext(ctx, "SELECT "+cols+" FROM orders")
		if e != nil {
			return nil, e
		}
		defer rows.Close()
		for rows.Next() {
			o, e := scan(rows)
			if e != nil {
				return nil, e
			}
			out = append(out, o)
		}
		return out, rows.Err()
	}
	pages := dynamodb.NewScanPaginator(client, &dynamodb.ScanInput{TableName: &table, ConsistentRead: aws.Bool(true)})
	for pages.HasMorePages() {
		p, e := pages.NextPage(ctx)
		if e != nil {
			return nil, e
		}
		for _, i := range p.Items {
			o, e := decode(i)
			if e != nil {
				return nil, e
			}
			out = append(out, o)
		}
	}
	return out, nil
}
func save(ctx context.Context, o Order, create bool) (Order, error) {
	if db != nil {
		if create {
			r, e := db.ExecContext(ctx, "INSERT INTO orders(customer,product,quantity,total,status) VALUES (?,?,?,?,?)", o.Customer, o.Product, o.Quantity, o.Total, o.Status)
			if e != nil {
				return o, e
			}
			o.ID, e = r.LastInsertId()
			if e != nil {
				return o, e
			}
		} else if _, e := db.ExecContext(ctx, "UPDATE orders SET status=? WHERE id=?", o.Status, o.ID); e != nil {
			return o, e
		}
		return findOrder(ctx, strconv.FormatInt(o.ID, 10))
	}
	condition := "attribute_exists(id)"
	if create {
		o.ID = rand.Int64N(1<<52) + 1
		o.CreatedAt = time.Now().UTC().Format(time.RFC3339)
		condition = "attribute_not_exists(id)"
	}
	data, e := json.Marshal(o)
	if e != nil {
		return o, e
	}
	i := key(strconv.FormatInt(o.ID, 10))
	i["payload"] = str(string(data))
	_, e = client.PutItem(ctx, &dynamodb.PutItemInput{TableName: &table, Item: i, ConditionExpression: &condition})
	return o, e
}
func handle(w http.ResponseWriter, r *http.Request) {
	ctx := r.Context()
	send := func(code int, data any) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(code)
		json.NewEncoder(w).Encode(data)
	}
	fail := func(e error) bool {
		if e == nil {
			return false
		}
		if errors.Is(e, sql.ErrNoRows) {
			send(404, map[string]string{"error": "orden no encontrada"})
		} else {
			log.Print(e)
			send(500, map[string]string{"error": "base de datos"})
		}
		return true
	}
	id := r.PathValue("id")
	var o Order
	var e error
	if id != "" {
		o, e = findOrder(ctx, id)
		if fail(e) {
			return
		}
	}
	switch r.Method {
	case "GET":
		if id != "" {
			send(200, o)
			return
		}
		orders, e := list(ctx)
		if !fail(e) {
			send(200, orders)
		}
	case "POST", "PUT":
		var b Order
		if json.NewDecoder(r.Body).Decode(&b) != nil || (id == "" && (b.Customer == "" || b.Product == "" || b.Quantity < 0 || b.Total < 0)) || (id != "" && b.Status == "") {
			send(400, map[string]string{"error": "datos inválidos"})
			return
		}
		code := 200
		if id == "" {
			o = b
			code = 201
			if o.Quantity == 0 {
				o.Quantity = 1
			}
			if o.Status == "" {
				o.Status = "pendiente"
			}
		} else {
			o.Status = b.Status
		}
		o, e = save(ctx, o, id == "")
		if !fail(e) {
			send(code, o)
		}
	case "DELETE":
		if db != nil {
			_, e = db.ExecContext(ctx, "DELETE FROM orders WHERE id=?", id)
		} else {
			_, e = client.DeleteItem(ctx, &dynamodb.DeleteItemInput{TableName: &table, Key: key(id)})
		}
		if !fail(e) {
			send(200, map[string]string{"eliminado": id})
		}
	}
}
func main() {
	if backend == "" {
		backend = "sqlite"
	}
	if backend == "dynamodb" && table != "" {
		cfg, e := config.LoadDefaultConfig(context.Background())
		if e != nil {
			log.Fatal(e)
		}
		client = dynamodb.NewFromConfig(cfg)
	} else if backend == "sqlite" {
		path := os.Getenv("DB_PATH")
		if path == "" {
			path = "/data/orders.db"
		}
		var e error
		db, e = sql.Open("sqlite", path)
		if e != nil {
			log.Fatal(e)
		}
		if _, e = db.Exec("CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT,customer TEXT NOT NULL,product TEXT NOT NULL,quantity INTEGER,total REAL,status TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP)"); e != nil {
			log.Fatal(e)
		}
	} else {
		log.Fatal("DB_BACKEND o TABLE_NAME inválido")
	}
	http.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]string{"estado": "ok", "servicio": "orders-api", "db": backend})
	})
	for _, route := range []string{"GET /orders", "POST /orders", "GET /orders/{id}", "PUT /orders/{id}", "DELETE /orders/{id}"} {
		http.HandleFunc(route, handle)
	}
	http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(404)
		w.Write([]byte(`{"error":"ruta no encontrada"}`))
	})
	log.Println("orders-api", backend)
	log.Fatal(http.ListenAndServe(":8002", nil))
}
