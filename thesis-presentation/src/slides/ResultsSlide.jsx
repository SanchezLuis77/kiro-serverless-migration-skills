import { motion } from 'framer-motion';

function ResultsSlide() {
  const comparison = [
    {
      aspect: 'Automatización',
      traditional: 'Generación de templates',
      thisProject: 'Generación + despliegue + validación'
    },
    {
      aspect: 'Cobertura',
      traditional: '40-60% típico',
      thisProject: '100%'
    },
    {
      aspect: 'Gaps críticos',
      traditional: 'No resueltos',
      thisProject: '3/3 resueltos'
    },
    {
      aspect: 'Validación',
      traditional: 'Sintaxis únicamente',
      thisProject: 'Despliegue funcional verificado'
    },
    {
      aspect: 'Esfuerzo',
      traditional: '30-40 días intervención',
      thisProject: '0 días (totalmente automatizado)'
    },
    {
      aspect: 'Reutilizable',
      traditional: 'No',
      thisProject: 'Sí (Skills reutilizables)'
    }
  ];

  const contributions = [
    {
      title: 'Metodológica',
      text: 'Framework de 5 Skills para migración Flask → AWS serverless',
      icon: '📚'
    },
    {
      title: 'Técnica',
      text: 'Resolución de 3 gaps críticos no abordados en literatura',
      icon: '🔧'
    },
    {
      title: 'Práctica',
      text: 'Skills open source reutilizables para PyMEs',
      icon: '💼'
    },
    {
      title: 'Empírica',
      text: 'Validación experimental con despliegue AWS real',
      icon: '🔬'
    }
  ];

  return (
    <div className="slide">
      <motion.h2
        initial={{ opacity: 0, y: -30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5 }}
      >
        Comparación con Estado del Arte
      </motion.h2>

      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.2, duration: 0.5 }}
        style={{ marginTop: '2rem' }}
      >
        <h3 style={{ marginBottom: '1rem' }}>Herramientas Tradicionales vs Este Proyecto</h3>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.8rem' }}>
          {comparison.map((item, index) => (
            <motion.div
              key={index}
              initial={{ opacity: 0, x: -50 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: 0.1 * index + 0.3, duration: 0.4 }}
              style={{
                display: 'grid',
                gridTemplateColumns: '150px 1fr 1fr',
                gap: '1rem',
                padding: '0.8rem',
                background: index % 2 === 0 ? '#f7fafc' : 'white',
                borderRadius: '8px',
                alignItems: 'center'
              }}
            >
              <strong style={{ color: '#667eea' }}>{item.aspect}</strong>
              <span style={{ color: '#718096' }}>{item.traditional}</span>
              <span style={{ color: '#48bb78', fontWeight: 'bold' }}>✅ {item.thisProject}</span>
            </motion.div>
          ))}
        </div>
      </motion.div>

      <motion.div
        initial={{ opacity: 0, y: 30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 1, duration: 0.5 }}
        style={{ marginTop: '2rem' }}
      >
        <h3 style={{ marginBottom: '1rem' }}>Contribuciones Académicas</h3>
        <div className="grid grid-2" style={{ gap: '1rem' }}>
          {contributions.map((contribution, index) => (
            <motion.div
              key={index}
              initial={{ opacity: 0, scale: 0.8 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ delay: 0.1 * index + 1.2, duration: 0.4 }}
              style={{
                background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
                padding: '1.5rem',
                borderRadius: '12px',
                color: 'white'
              }}
            >
              <p style={{ fontSize: '2rem', marginBottom: '0.5rem' }}>{contribution.icon}</p>
              <h4 style={{ fontSize: '1.2rem', marginBottom: '0.5rem', color: 'white' }}>
                {contribution.title}
              </h4>
              <p style={{ fontSize: '1rem', color: 'rgba(255,255,255,0.95)' }}>
                {contribution.text}
              </p>
            </motion.div>
          ))}
        </div>
      </motion.div>
    </div>
  );
}

export default ResultsSlide;
