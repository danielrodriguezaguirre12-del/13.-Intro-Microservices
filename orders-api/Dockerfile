FROM golang:1.23-alpine AS build
WORKDIR /src
COPY go.mod ./
COPY main.go ./
RUN go mod tidy && CGO_ENABLED=0 go build -o orders-api .

FROM alpine:3.20
WORKDIR /app
COPY --from=build /src/orders-api .
ENV DB_PATH=/data/orders.db
RUN mkdir -p /data
EXPOSE 8002
CMD ["./orders-api"]
