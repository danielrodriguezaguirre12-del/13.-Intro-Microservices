package auth;

import com.google.gson.Gson;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.*;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.sql.*;
import java.time.Instant;
import java.util.*;

public class Main {
    static final String DB = "jdbc:sqlite:" + System.getenv().getOrDefault("DB_PATH", "/data/auth.db");
    static final String backend = System.getenv().getOrDefault("DB_BACKEND", "sqlite");
    static final String table = System.getenv("TABLE_NAME");
    static final Gson json = new Gson();
    static DynamoDbClient client;
    record Credentials(String username, String password) {}
    record Attempt(String username, boolean success, String created_at) {}

    public static void main(String[] args) throws Exception {
        if (backend.equals("dynamodb") && table != null) {
            client = DynamoDbClient.create();
        } else if (backend.equals("sqlite")) {
            try (Connection c = DriverManager.getConnection(DB); Statement s = c.createStatement()) {
                s.execute("CREATE TABLE IF NOT EXISTS credentials (username TEXT PRIMARY KEY, password TEXT NOT NULL)");
                s.execute("CREATE TABLE IF NOT EXISTS login_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, success INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP)");
            }
        } else throw new IllegalArgumentException("DB_BACKEND o TABLE_NAME");
        HttpServer server = HttpServer.create(new InetSocketAddress(8001), 0);
        server.createContext("/", Main::handle);
        server.start();
        System.out.println("auth-api " + backend);
    }

    static byte[] derive(String password, byte[] salt) throws GeneralSecurityException {
        var spec = new PBEKeySpec(password.toCharArray(), salt, 600000, 256);
        return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).getEncoded();
    }

    static AttributeValue s(String value) { return AttributeValue.builder().s(value).build(); }
    static void put(String id, String value) {
        client.putItem(b -> b.tableName(table).item(Map.of("id", s(id), "payload", s(value)))
            .conditionExpression("attribute_not_exists(id)"));
    }

    static boolean register(String user, String password) throws Exception {
        byte[] salt = new byte[16];
        new SecureRandom().nextBytes(salt);
        var enc = Base64.getEncoder();
        String hash = enc.encodeToString(salt) + ":" + enc.encodeToString(derive(password,salt));
        if (client != null) {
            try { put("user#" + user, hash); return true; }
            catch (ConditionalCheckFailedException e) { return false; }
        }
        try (Connection c = DriverManager.getConnection(DB);
             var p = c.prepareStatement("INSERT OR IGNORE INTO credentials VALUES(?,?)")) {
            p.setString(1,user);
            p.setString(2,hash);
            return p.executeUpdate() == 1;
        }
    }

    static String lookup(String user) throws SQLException {
        if (client != null) {
            var item = client.getItem(b -> b.tableName(table).key(Map.of("id",s("user#" + user))).consistentRead(true)).item();
            return item.isEmpty() ? null : item.get("payload").s();
        }
        try (Connection c = DriverManager.getConnection(DB);
             var p = c.prepareStatement("SELECT password FROM credentials WHERE username=?")) {
            p.setString(1,user);
            var rs = p.executeQuery();
            return rs.next() ? rs.getString(1) : null;
        }
    }

    static boolean login(String user, String password) throws Exception {
        String hash = lookup(user);
        boolean valid = false;
        if (hash != null && hash.contains(":")) {
            var parts = hash.split(":");
            var dec = Base64.getDecoder();
            valid = MessageDigest.isEqual(dec.decode(parts[1]), derive(password,dec.decode(parts[0])));
        }
        if (client != null) {
            put("log#" + UUID.randomUUID(),json.toJson(new Attempt(user,valid,Instant.now().toString())));
        } else try (Connection c = DriverManager.getConnection(DB);
                    var p = c.prepareStatement("INSERT INTO login_logs (username,success) VALUES (?,?)")) {
            p.setString(1,user);
            p.setBoolean(2,valid);
            p.executeUpdate();
        }
        return valid;
    }

    static List<Attempt> logins() throws SQLException {
        var result = new ArrayList<Attempt>();
        if (client != null) {
            var scan = ScanRequest.builder().tableName(table).consistentRead(true)
                .filterExpression("begins_with(id, :prefix)").expressionAttributeValues(Map.of(":prefix",s("log#"))).build();
            for (var item : client.scanPaginator(scan).items())
                result.add(json.fromJson(item.get("payload").s(), Attempt.class));
        } else try (Connection c = DriverManager.getConnection(DB);
                    var rs = c.createStatement().executeQuery("SELECT * FROM login_logs")) {
            while (rs.next()) result.add(new Attempt(rs.getString("username"),rs.getBoolean("success"),rs.getString("created_at")));
        }
        return result;
    }

    static void handle(HttpExchange ex) throws IOException {
        String route = ex.getRequestMethod() + " " + ex.getRequestURI().getPath();
        try {
            switch (route) {
                case "GET /health" -> send(ex,200,Map.of("estado","ok","servicio","auth-api","db",backend));
                case "GET /logins" -> send(ex,200,logins());
                case "POST /login", "POST /register" -> {
                    var body = new String(ex.getRequestBody().readNBytes(8192), StandardCharsets.UTF_8);
                    var d = json.fromJson(body,Credentials.class);
                    if (d == null || d.username == null || !d.username.matches("[A-Za-z0-9_.-]{1,64}") ||
                        d.password == null || d.password.length() < 8 || d.password.length() > 256) {
                        send(ex,400,Map.of("error","Revisa username y password (8 a 256 caracteres)"));
                    } else if (route.endsWith("/register")) {
                        boolean ok = register(d.username,d.password);
                        send(ex,ok ? 201 : 409,Map.of("registered",ok));
                    } else {
                        boolean ok = login(d.username,d.password);
                        send(ex,ok ? 200 : 401,Map.of("valid",ok));
                    }
                }
                default -> send(ex,404,Map.of("error","ruta no encontrada"));
            }
        } catch (com.google.gson.JsonParseException e) {
            send(ex,400,Map.of("error","JSON inválido"));
        } catch (Exception e) {
            System.err.println(e.getClass().getName());
            send(ex,500,Map.of("error","almacenamiento"));
        }
    }

    static void send(HttpExchange ex, int status, Object data) throws IOException {
        byte[] b = json.toJson(data).getBytes(StandardCharsets.UTF_8);
        ex.getResponseHeaders().set("Content-Type","application/json");
        ex.sendResponseHeaders(status,b.length);
        try (var os = ex.getResponseBody()) { os.write(b); }
        System.out.println(ex.getRequestURI().getPath() + " " + status);
    }
}
