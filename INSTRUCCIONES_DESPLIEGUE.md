# 🚀 Instrucciones de Despliegue - Sitio Web de Presentación

## ✅ Estado Actual

- ✅ Sitio web creado con React + Vite + Framer Motion
- ✅ 7 slides implementadas con contenido completo
- ✅ Build compilado exitosamente (816 KB)
- ✅ Código subido a GitHub (commit 64efaac)
- ⏳ **Falta:** Desplegar en GitHub Pages

---

## 🎯 Desplegar AHORA (5 minutos)

### Paso 1: Abrir PowerShell y navegar al proyecto

```powershell
cd C:\Users\lsancheor\Desktop\docs\maestria\Proyecto-Grado\kiro-serverless-migration-skills\thesis-presentation
```

### Paso 2: Desplegar a GitHub Pages

```powershell
npm run deploy
```

**Esto hará:**
1. Compilar el proyecto (vite build)
2. Crear rama `gh-pages` en GitHub
3. Subir el contenido compilado

**Tiempo estimado:** 2-3 minutos

### Paso 3: Habilitar GitHub Pages (primera vez solamente)

1. Ir a: https://github.com/SanchezLuis77/kiro-serverless-migration-skills/settings/pages
2. En **"Source"**, seleccionar:
   - Branch: `gh-pages`
   - Folder: `/ (root)`
3. Click en **"Save"**
4. Esperar 2-3 minutos

### Paso 4: Verificar que funciona

**URL del sitio:** https://sanchezluis77.github.io/kiro-serverless-migration-skills/

Abrir la URL y verificar:
- ✅ Se carga la portada
- ✅ Navegación funciona (←, →, Espacio)
- ✅ Las 7 slides se ven correctamente
- ✅ Animaciones funcionan
- ✅ Gráficos se renderizan

---

## 🔧 Troubleshooting

### Error: "Failed to get remote"

```powershell
# Verificar conexión con GitHub
git remote -v

# Debería mostrar:
# origin  https://github.com/SanchezLuis77/kiro-serverless-migration-skills.git (fetch)
# origin  https://github.com/SanchezLuis77/kiro-serverless-migration-skills.git (push)
```

### Error: "Permission denied"

```powershell
# Autenticarse con GitHub
gh auth login
```

O configurar token personal de GitHub.

### El sitio muestra 404

1. Verificar que GitHub Pages esté habilitado (Settings > Pages)
2. Verificar que apunta a rama `gh-pages`
3. Esperar 3-5 minutos (GitHub tarda en actualizar)
4. Limpiar caché del navegador (Ctrl+Shift+R)

---

## 📱 Probar el Sitio

Una vez desplegado, abrir:

**URL:** https://sanchezluis77.github.io/kiro-serverless-migration-skills/

### Navegación con teclado:
- `→` o `Espacio`: Siguiente slide
- `←`: Slide anterior
- `Home`: Primera slide
- `End`: Última slide
- `1` a `7`: Ir directamente a slide 1-7
- `F11`: Modo fullscreen

### Navegación con mouse:
- Botones `←` y `→` (abajo en el centro)
- Click en indicadores de slide (derecha)

---

## 🎓 Durante la Presentación (Miércoles)

### Preparación (10 minutos antes)

1. **Abrir la URL:**
   ```
   https://sanchezluis77.github.io/kiro-serverless-migration-skills/
   ```

2. **Activar modo fullscreen:**
   - Presionar `F11`

3. **Verificar navegación:**
   - Probar `→` para avanzar
   - Probar `←` para retroceder

4. **Tener backup local:**
   - Copiar carpeta `thesis-presentation/dist/` a USB
   - Por si falla internet, abrir `dist/index.html` localmente

### Durante la presentación (10 minutos)

**Slide 1: Portada** (30 seg)
- Presentarse
- Mencionar objetivo general

**Slide 2: Objetivos** (2 min)
- Explicar cumplimiento 100% de objetivos
- Destacar: cobertura 100% vs target 85%

**Slide 3: Arquitectura** (2 min)
- Mostrar los 5 Skills
- Total: 5,590 LOC
- Gaps críticos resueltos

**Slide 4: Métricas** (1.5 min)
- Gráfico comparativo
- 100% cobertura, 0.5h ejecución

**Slide 5: Despliegue AWS** (2 min)
- 4 stacks CloudFormation
- API Gateway público
- 16 minutos despliegue

**Slide 6: Comparación** (1.5 min)
- Tabla: tradicional vs este proyecto
- Contribuciones académicas

**Slide 7: Conclusiones** (30 seg)
- Resumen de logros
- Gracias + preguntas

---

## 🎯 Checklist Pre-Presentación

**Hoy (antes del miércoles):**
- [ ] Ejecutar `npm run deploy`
- [ ] Verificar que la URL funciona
- [ ] Habilitar GitHub Pages en Settings
- [ ] Probar navegación con teclado
- [ ] Probar modo fullscreen (F11)
- [ ] Copiar backup local (`dist/`) a USB

**Miércoles (día de presentación):**
- [ ] Abrir URL 10 min antes
- [ ] Activar fullscreen (F11)
- [ ] Verificar que funciona
- [ ] Tener backup en USB por si falla internet

---

## 💾 Backup Local (Plan B)

Si falla internet durante la presentación:

1. Abrir carpeta: `C:\Users\lsancheor\Desktop\docs\maestria\Proyecto-Grado\kiro-serverless-migration-skills\thesis-presentation\dist\`

2. Hacer doble click en: `index.html`

3. Se abre en el navegador (funciona sin internet)

---

## 🔄 Actualizar la Presentación

Si necesitas hacer cambios después de desplegar:

```powershell
# 1. Editar archivos en src/slides/...

# 2. Volver a desplegar
cd thesis-presentation
npm run deploy

# Los cambios estarán en vivo en 2-3 minutos
```

---

## 📞 Contacto de Emergencia

Si hay problemas técnicos durante la presentación:

**Plan A:** URL en vivo  
https://sanchezluis77.github.io/kiro-serverless-migration-skills/

**Plan B:** Backup local  
`thesis-presentation/dist/index.html`

**Plan C:** PDF  
Ctrl+P desde el navegador → Guardar como PDF

---

## ✅ Resumen Ejecutivo

**Lo que ya tienes:**
- ✅ Sitio web completo (7 slides)
- ✅ Código en GitHub
- ✅ Build compilado
- ✅ Documentación completa

**Lo que falta (hacer HOY):**
1. Ejecutar `npm run deploy`
2. Habilitar GitHub Pages en Settings
3. Verificar URL funciona
4. Copiar backup a USB

**Tiempo total:** 10 minutos

---

**URL del sitio:** https://sanchezluis77.github.io/kiro-serverless-migration-skills/  
**Fecha límite:** Antes del miércoles (presentación)  
**Duración presentación:** 10 minutos  
**Número de slides:** 7  

¡Éxito en tu presentación! 🎓🚀
