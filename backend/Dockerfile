FROM node:22-alpine

# Crear usuario no-root para mayor seguridad
RUN addgroup -g 1001 -S nodejs
RUN adduser -S parseuser -u 1001

WORKDIR /parse-server

# Cambiar propietario del directorio de trabajo
RUN chown -R parseuser:nodejs /parse-server

# Crear directorio para archivos persistentes y ajustar permisos
RUN mkdir -p /parse-server/files/uploads && chown -R parseuser:nodejs /parse-server/files

# Copiar archivos de configuración de dependencias
COPY package.json ./

# Instalar dependencias
RUN npm install --production --silent

# Copiar el resto de la aplicación
COPY . .

# Cambiar propietario de todos los archivos
RUN chown -R parseuser:nodejs /parse-server

# Cambiar al usuario no-root
USER parseuser

EXPOSE 1337

CMD ["npm", "start"]