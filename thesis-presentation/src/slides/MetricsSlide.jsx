import { motion } from 'framer-motion';
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts';

function MetricsSlide() {
  const coverageData = [
    { name: 'Baseline', cobertura: 62, gaps: 3 },
    { name: 'Target', cobertura: 85, gaps: 0 },
    { name: 'Kiro + Skills', cobertura: 100, gaps: 0 }
  ];

  const metrics = [
    { label: 'Cobertura Endpoints', baseline: '62%', achieved: '100%', improvement: '+38%' },
    { label: 'Gaps Críticos', baseline: '3/3', achieved: '0/3', improvement: '100% resueltos' },
    { label: 'Templates Válidos', baseline: '3-4', achieved: '7', improvement: '+75%' },
    { label: 'Tiempo Ejecución', baseline: 'N/A', achieved: '0.5h', improvement: '< 2h target' }
  ];

  return (
    <div className="slide">
      <motion.h2
        initial={{ opacity: 0, y: -30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5 }}
      >
        Métricas y Resultados del Experimento T3
      </motion.h2>

      <div className="grid grid-2" style={{ marginTop: '2rem', gap: '2rem' }}>
        <motion.div
          initial={{ opacity: 0, x: -50 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ delay: 0.2, duration: 0.5 }}
        >
          <h3 style={{ marginBottom: '1rem' }}>Comparación de Cobertura</h3>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={coverageData}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" />
              <YAxis />
              <Tooltip />
              <Legend />
              <Bar dataKey="cobertura" fill="#667eea" name="Cobertura %" />
            </BarChart>
          </ResponsiveContainer>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, x: 50 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ delay: 0.4, duration: 0.5 }}
        >
          <h3 style={{ marginBottom: '1rem' }}>Métricas Clave</h3>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            {metrics.map((metric, index) => (
              <motion.div
                key={index}
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: 0.1 * (index + 1) + 0.5, duration: 0.4 }}
                style={{
                  background: 'linear-gradient(135deg, #48bb78 0%, #38b2ac 100%)',
                  padding: '1rem',
                  borderRadius: '10px',
                  color: 'white'
                }}
              >
                <p style={{ fontSize: '1.1rem', marginBottom: '0.3rem', color: 'white' }}>
                  <strong>{metric.label}</strong>
                </p>
                <p style={{ fontSize: '1rem', color: 'rgba(255,255,255,0.9)' }}>
                  Baseline: {metric.baseline} → Alcanzado: <strong>{metric.achieved}</strong>
                </p>
                <p style={{ fontSize: '0.95rem', color: 'rgba(255,255,255,0.95)', fontWeight: 'bold' }}>
                  {metric.improvement}
                </p>
              </motion.div>
            ))}
          </div>
        </motion.div>
      </div>

      <motion.div
        initial={{ opacity: 0, y: 30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 1, duration: 0.5 }}
        style={{
          marginTop: '2rem',
          padding: '1.5rem',
          background: 'linear-gradient(135deg, #f093fb 0%, #f5576c 100%)',
          borderRadius: '15px',
          textAlign: 'center',
          color: 'white'
        }}
      >
        <p style={{ fontSize: '1.4rem', fontWeight: 'bold', color: 'white' }}>
          🎯 Objetivo superado: 100% cobertura (target: ≥85%)
        </p>
      </motion.div>
    </div>
  );
}

export default MetricsSlide;
