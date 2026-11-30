# Guía de Despliegue en GitHub Pages

## Opción 1: Despliegue Automático con npm (Recomendado)

### Paso 1: Asegurar que el repositorio esté actualizado

```bash
# Desde la raíz del proyecto kiro-serverless-migration-skills
git add .
git commit -m "feat: Add thesis presentation website"
git push origin main
```

### Paso 2: Desplegar la presentación

```bash
# Entrar a la carpeta de presentación
cd thesis-presentation

# Compilar y desplegar automáticamente
npm run deploy
```

Este comando:
1. Compila el proyecto para producción
2. Crea/actualiza la rama `gh-pages`
3. Publica el contenido de `dist/` en GitHub Pages

### Paso 3: Habilitar GitHub Pages (primera vez solamente)

1. Ve a tu repositorio en GitHub: https://github.com/SanchezLuis77/kiro-serverless-migration-skills
2. Ve a **Settings** > **Pages**
3. En **Source**, selecciona la rama `gh-pages` y carpeta `/ (root)`
4. Haz clic en **Save**
5. Espera 2-3 minutos

**URL final:** https://sanchezluis77.github.io/kiro-serverless-migration-skills/

---

## Opción 2: Despliegue Manual

### Paso 1: Compilar

```bash
cd thesis-presentation
npm run build
```

Esto genera la carpeta `dist/` con los archivos estáticos.

### Paso 2: Subir a GitHub Pages manualmente

```bash
# Instalar gh-pages si no está instalado
npm install -g gh-pages

# Desplegar carpeta dist/
npx gh-pages -d dist
```

---

## Opción 3: GitHub Actions (CI/CD Automático)

Crear archivo `.github/workflows/deploy-presentation.yml`:

```yaml
name: Deploy Presentation

on:
  push:
    branches:
      - main
    paths:
      - 'thesis-presentation/**'

jobs:
  deploy:
    runs-on: ubuntu-latest
    
    steps:
      - name: Checkout
        uses: actions/checkout@v3
      
      - name: Setup Node.js
        uses: actions/setup-node@v3
        with:
          node-version: '18'
      
      - name: Install dependencies
        working-directory: ./thesis-presentation
        run: npm ci
      
      - name: Build
        working-directory: ./thesis-presentation
        run: npm run build
      
      - name: Deploy to GitHub Pages
        uses: peaceiris/actions-gh-pages@v3
        with:
          github_token: ${{ secrets.GITHUB_TOKEN }}
          publish_dir: ./thesis-presentation/dist
```

Cada vez que hagas push a `main` y cambies algo en `thesis-presentation/`, se desplegará automáticamente.

---

## Verificar Despliegue

1. Ve a **Actions** en tu repositorio para ver el progreso
2. Verifica que GitHub Pages esté habilitado en **Settings** > **Pages**
3. Abre la URL: https://sanchezluis77.github.io/kiro-serverless-migration-skills/

---

## Actualizar la Presentación

```bash
# Hacer cambios en src/slides/...
# Luego:

cd thesis-presentation
npm run deploy
```

Los cambios estarán en vivo en 2-3 minutos.

---

## Troubleshooting

### Error: "Failed to get remote" al desplegar

```bash
# Verificar que el remote origin esté configurado
git remote -v

# Si no está configurado:
git remote add origin https://github.com/SanchezLuis77/kiro-serverless-migration-skills.git
```

### Error: "Permission denied"

```bash
# Autenticarse con GitHub
gh auth login

# O usar token personal de GitHub (Settings > Developer settings > Personal access tokens)
```

### El sitio no se actualiza

1. Verificar que `gh-pages` branch existe
2. Verificar que GitHub Pages apunta a `gh-pages` en Settings
3. Limpiar caché del navegador (Ctrl+F5)
4. Esperar 3-5 minutos

### Página 404 al navegar

Esto es normal en GitHub Pages con React Router. La solución está en `vite.config.js`:

```javascript
export default defineConfig({
  base: '/kiro-serverless-migration-skills/',  // ← Debe coincidir con nombre del repo
  ...
})
```

---

## Desarrollo Local

```bash
# Servidor de desarrollo
cd thesis-presentation
npm run dev
# Abre http://localhost:5173
```

---

## Checklist Pre-Presentación

- [ ] Compilar: `npm run build`
- [ ] Verificar que no hay errores
- [ ] Desplegar: `npm run deploy`
- [ ] Verificar URL en vivo: https://sanchezluis77.github.io/kiro-serverless-migration-skills/
- [ ] Probar navegación con teclado (←, →, Espacio)
- [ ] Probar navegación con mouse (botones, indicadores)
- [ ] Verificar que todas las 7 slides se ven correctamente
- [ ] Probar en modo presentación (F11 para fullscreen)
- [ ] Tener backup: Descargar `dist/` localmente por si falla internet

---

**Tiempo estimado de despliegue:** 2-5 minutos  
**Requisitos:** Node.js 18+, npm, git, cuenta GitHub
