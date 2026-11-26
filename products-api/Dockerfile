FROM node:22-alpine
WORKDIR /app
COPY package.json .
RUN npm install --omit=dev
COPY server.js .
ENV DB_PATH=/data/products.db
RUN mkdir -p /data
EXPOSE 8003
CMD ["node", "server.js"]
