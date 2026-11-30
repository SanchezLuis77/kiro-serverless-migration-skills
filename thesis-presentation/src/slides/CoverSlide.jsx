import { motion } from 'framer-motion';

function CoverSlide() {
  return (
    <div className="slide text-center">
      <motion.div
        initial={{ opacity: 0, y: -50 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.8 }}
      >
        <h1 style={{ fontSize: '3rem', marginBottom: '2rem' }}>
          Agent Skills para Migración de <br />
          Monolitos Flask a AWS Serverless
        </h1>
      </motion.div>

      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.3, duration: 0.8 }}
      >
        <p style={{ fontSize: '1.5rem', marginBottom: '3rem', color: '#4a5568' }}>
          Incremento de cobertura automatizada del 62% al 100%
        </p>
      </motion.div>

      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.6, duration: 0.8 }}
        style={{ marginTop: '4rem' }}
      >
        <p style={{ fontSize: '1.3rem', marginBottom: '0.5rem' }}>
          <strong>Estudiante:</strong> Luis Gerardo Sánchez Ordóñez
        </p>
        <p style={{ fontSize: '1.3rem', marginBottom: '0.5rem' }}>
          <strong>Director:</strong> Juan Gabriel Quintero Barbosa
        </p>
        <p style={{ fontSize: '1.3rem', marginBottom: '0.5rem' }}>
          <strong>Programa:</strong> Maestría en Ingeniería de Software
        </p>
        <p style={{ fontSize: '1.3rem' }}>
          <strong>Institución:</strong> Pontificia Universidad Javeriana Cali
        </p>
      </motion.div>

      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.9, duration: 0.8 }}
        style={{ marginTop: '3rem' }}
      >
        <p style={{ fontSize: '1.1rem', color: '#718096' }}>
          Noviembre 2026
        </p>
      </motion.div>
    </div>
  );
}

export default CoverSlide;
