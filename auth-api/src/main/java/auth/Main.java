package auth;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.sql.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class Main {
    static final String DB = "jdbc:sqlite:" + System.getenv().getOrDefault("DB_PATH", "/data/auth.db");

    public static void main(String[] args) throws Exception {
        // Crear tablas y un usuario de prueba
        try (Connection c = DriverManager.getConnection(DB); Statement s = c.createStatement()) {
            s.execute("CREATE TABLE IF NOT EXISTS credentials (username TEXT PRIMARY KEY, password TEXT NOT NULL)");
            s.execute("CREATE TABLE IF NOT EXISTS login_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                    + "username TEXT, success INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP)");
            s.execute("INSERT OR IGNORE INTO credentials VALUES ('admin', 'admin123')");
        }

        HttpServer server = HttpServer.create(new InetSocketAddress(8001), 0);
        server.createContext("/health", ex -> send(ex, 200, "{\"estado\":\"ok\",\"servicio\":\"auth-api\"}"));
        server.createContext("/login", Main::login);
        server.createContext("/logins", Main::logins);
        server.start();
        System.out.println("auth-api escuchando en el puerto 8001");
    }

    // POST /login  {"username":"...","password":"..."}
    static void login(HttpExchange ex) throws java.io.IOException {
        String body = new String(ex.getRequestBody().readAllBytes());
        String user = field(body, "username"), pass = field(body, "password");
        boolean valid = false;
        try (Connection c = DriverManager.getConnection(DB)) {
            PreparedStatement p = c.prepareStatement("SELECT 1 FROM credentials WHERE username=? AND password=?");
            p.setString(1, user);
            p.setString(2, pass);
            valid = p.executeQuery().next();

            PreparedStatement log = c.prepareStatement("INSERT INTO login_logs (username, success) VALUES (?, ?)");
            log.setString(1, user);
            log.setInt(2, valid ? 1 : 0);
            log.executeUpdate();
        } catch (SQLException e) {
            send(ex, 500, "{\"error\":\"error de base de datos\"}");
            return;
        }
        if (valid) send(ex, 200, "{\"valid\":true,\"mensaje\":\"credenciales validas\"}");
        else send(ex, 401, "{\"valid\":false,\"mensaje\":\"credenciales invalidas\"}");
    }

    // GET /logins  -> historial de intentos guardado en auth.db
    static void logins(HttpExchange ex) throws java.io.IOException {
        StringBuilder sb = new StringBuilder("[");
        try (Connection c = DriverManager.getConnection(DB);
             ResultSet r = c.createStatement().executeQuery("SELECT * FROM login_logs")) {
            while (r.next()) {
                if (sb.length() > 1) sb.append(',');
                sb.append(String.format("{\"id\":%d,\"username\":\"%s\",\"success\":%b,\"created_at\":\"%s\"}",
                        r.getInt("id"), r.getString("username"), r.getInt("success") == 1, r.getString("created_at")));
            }
        } catch (SQLException e) {
            send(ex, 500, "{\"error\":\"error de base de datos\"}");
            return;
        }
        send(ex, 200, sb.append(']').toString());
    }

    static String field(String json, String name) {
        Matcher m = Pattern.compile("\"" + name + "\"\\s*:\\s*\"([^\"]*)\"").matcher(json);
        return m.find() ? m.group(1) : null;
    }

    static void send(HttpExchange ex, int status, String json) throws java.io.IOException {
        byte[] b = json.getBytes();
        ex.getResponseHeaders().set("Content-Type", "application/json");
        ex.sendResponseHeaders(status, b.length);
        try (OutputStream os = ex.getResponseBody()) { os.write(b); }
    }
}
