# Presentación de Tesis - Agent Skills para Migración Serverless

Sitio web de presentación para la defensa de tesis de Maestría en Ingeniería de Software.

## 🚀 Demo en Vivo

**URL:** https://sanchezluis77.github.io/kiro-serverless-migration-skills/

## 📋 Contenido

La presentación incluye 7 slides:

1. **Portada** - Título, autor, director, institución
2. **Objetivos** - Cumplimiento 100% de objetivos del anteproyecto
3. **Arquitectura** - 5 Agent Skills implementados (5,590 LOC)
4. **Métricas** - Resultados del experimento T3 (100% cobertura)
5. **Despliegue AWS** - Infraestructura funcional verificada
6. **Comparación** - Estado del arte vs este proyecto
7. **Conclusiones** - Logros y contribuciones

## 🎮 Navegación

- **Teclado:**
  - `→` o `Espacio`: Siguiente slide
  - `←`: Slide anterior
  - `Home`: Primera slide
  - `End`: Última slide
  - `1-7`: Ir directamente a slide específico

- **Mouse:**
  - Botones de navegación (abajo)
  - Indicadores de slide (derecha)

## 💻 Desarrollo Local

```bash
# Instalar dependencias
npm install

# Iniciar servidor de desarrollo
npm run dev

# Compilar para producción
npm run build

# Vista previa de producción
npm run preview
```

## 🌐 Desplegar a GitHub Pages

```bash
# Compilar y desplegar automáticamente
npm run deploy
```

El sitio se publicará en: `https://sanchezluis77.github.io/kiro-serverless-migration-skills/`

## 🛠️ Tecnologías

- **React 19** - Framework UI
- **Vite 8** - Build tool
- **Framer Motion** - Animaciones
- **Recharts** - Gráficos interactivos
- **GitHub Pages** - Hosting

## 📱 Responsive

La presentación está optimizada para:
- Desktop (1920x1080 - recomendado)
- Laptop (1366x768)
- Tablet (768px)
- Mobile (hasta 480px)

## ⌨️ Comandos Útiles

```bash
# Desarrollo
npm run dev        # Servidor de desarrollo en http://localhost:5173

# Producción
npm run build      # Compilar para producción (carpeta dist/)
npm run preview    # Vista previa de build

# Despliegue
npm run deploy     # Compilar y desplegar a GitHub Pages
```

## 📂 Estructura del Proyecto

```
thesis-presentation/
├── src/
│   ├── slides/
│   │   ├── CoverSlide.jsx           # Slide 1: Portada
│   │   ├── ObjectivesSlide.jsx      # Slide 2: Objetivos
│   │   ├── ArchitectureSlide.jsx    # Slide 3: Arquitectura
│   │   ├── MetricsSlide.jsx         # Slide 4: Métricas
│   │   ├── DeploymentSlide.jsx      # Slide 5: Despliegue AWS
│   │   ├── ResultsSlide.jsx         # Slide 6: Comparación
│   │   └── ConclusionsSlide.jsx     # Slide 7: Conclusiones
│   ├── App.jsx                      # Componente principal
│   ├── App.css                      # Estilos globales
│   └── main.jsx                     # Entry point
├── package.json
├── vite.config.js                   # Configuración Vite
└── README.md
```

## 🎨 Personalización

Para modificar contenido de slides, editar archivos en `src/slides/`.

Para cambiar colores o estilos, editar `src/App.css`.

## 📝 Notas para la Presentación

**Duración objetivo:** 10 minutos

**Distribución de tiempo sugerida:**
- Slide 1 (Portada): 30 segundos
- Slide 2 (Objetivos): 2 minutos
- Slide 3 (Arquitectura): 2 minutos
- Slide 4 (Métricas): 1.5 minutos
- Slide 5 (Despliegue AWS): 2 minutos
- Slide 6 (Comparación): 1.5 minutos
- Slide 7 (Conclusiones): 30 segundos

## 👨‍💻 Autor

**Luis Gerardo Sánchez Ordóñez**  
Maestría en Ingeniería de Software  
Pontificia Universidad Javeriana Cali  
Noviembre 2026

## 📧 Contacto

- Email: sanchezluis777@javerianacali.edu.co
- GitHub: https://github.com/SanchezLuis77
- Repo: https://github.com/SanchezLuis77/kiro-serverless-migration-skills

---

**Proyecto:** Agent Skills para Migración de Monolitos Flask a AWS Serverless  
**Director:** Juan Gabriel Quintero Barbosa  
**Defensa:** Enero 19, 2027
