import { motion } from 'framer-motion';

function ConclusionsSlide() {
  const achievements = [
    '5 Agent Skills implementados (5,590 LOC)',
    '100% cobertura de endpoints (supera target de 85% por +15%)',
    '3/3 gaps críticos resueltos',
    'Infraestructura AWS desplegada y funcional',
    'Skills publicados como open source',
    '0 intervenciones manuales (vs 37-40 días baseline)'
  ];

  return (
    <div className="slide text-center">
      <motion.h2
        initial={{ opacity: 0, y: -30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5 }}
        style={{ marginBottom: '2rem' }}
      >
        Conclusiones
      </motion.h2>

      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.3, duration: 0.5 }}
        style={{
          background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
          padding: '2rem',
          borderRadius: '20px',
          color: 'white',
          marginBottom: '2rem'
        }}
      >
        <h3 style={{ fontSize: '2rem', marginBottom: '1.5rem', color: 'white' }}>
          ✅ Todos los objetivos cumplidos al 100%
        </h3>
        <div style={{ textAlign: 'left', maxWidth: '800px', margin: '0 auto' }}>
          {achievements.map((achievement, index) => (
            <motion.p
              key={index}
              initial={{ opacity: 0, x: -30 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: 0.1 * index + 0.5, duration: 0.4 }}
              style={{
                fontSize: '1.3rem',
                marginBottom: '1rem',
                paddingLeft: '2rem',
                position: 'relative',
                color: 'white'
              }}
            >
              <span style={{
                position: 'absolute',
                left: 0,
                color: '#48bb78',
                fontSize: '1.5rem',
                fontWeight: 'bold'
              }}>✓</span>
              {achievement}
            </motion.p>
          ))}
        </div>
      </motion.div>

      <motion.div
        initial={{ opacity: 0, y: 30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 1.2, duration: 0.5 }}
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(3, 1fr)',
          gap: '1.5rem',
          marginTop: '2rem'
        }}
      >
        <div style={{
          background: 'linear-gradient(135deg, #48bb78 0%, #38b2ac 100%)',
          padding: '2rem',
          borderRadius: '15px',
          color: 'white'
        }}>
          <p style={{ fontSize: '3rem', fontWeight: 'bold', marginBottom: '0.5rem', color: 'white' }}>100%</p>
          <p style={{ fontSize: '1.2rem', color: 'white' }}>Implementación completa</p>
        </div>
        <div style={{
          background: 'linear-gradient(135deg, #f093fb 0%, #f5576c 100%)',
          padding: '2rem',
          borderRadius: '15px',
          color: 'white'
        }}>
          <p style={{ fontSize: '3rem', fontWeight: 'bold', marginBottom: '0.5rem', color: 'white' }}>100%</p>
          <p style={{ fontSize: '1.2rem', color: 'white' }}>Experimentación validada</p>
        </div>
        <div style={{
          background: 'linear-gradient(135deg, #fa709a 0%, #fee140 100%)',
          padding: '2rem',
          borderRadius: '15px',
          color: 'white'
        }}>
          <p style={{ fontSize: '3rem', fontWeight: 'bold', marginBottom: '0.5rem', color: 'white' }}>ON TRACK</p>
          <p style={{ fontSize: '1.2rem', color: 'white' }}>Defensa Enero 19, 2027</p>
        </div>
      </motion.div>

      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 1.6, duration: 0.5 }}
        style={{ marginTop: '3rem' }}
      >
        <h3 style={{ fontSize: '2rem', marginBottom: '1rem', color: '#667eea' }}>
          ¡Gracias!
        </h3>
        <p style={{ fontSize: '1.3rem', color: '#4a5568' }}>
          Luis Gerardo Sánchez Ordóñez<br />
          sanchezluis777@javerianacali.edu.co
        </p>
        <p style={{ fontSize: '1.1rem', color: '#718096', marginTop: '1rem' }}>
          GitHub: github.com/SanchezLuis77/kiro-serverless-migration-skills
        </p>
      </motion.div>
    </div>
  );
}

export default ConclusionsSlide;
