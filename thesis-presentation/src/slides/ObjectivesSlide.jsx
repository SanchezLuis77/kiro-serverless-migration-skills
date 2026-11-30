import { motion } from 'framer-motion';

function ObjectivesSlide() {
  const objectives = [
    {
      title: "Objetivo General",
      text: "Incrementar cobertura de migración automatizada desde 62% hasta >85%",
      result: "✅ 100% alcanzado (29/29 endpoints)"
    },
    {
      title: "Objetivo 1: Caracterizar Gaps",
      text: "Documentar 14 gaps, clasificar en 4 causas raíz",
      result: "✅ 3/3 gaps críticos resueltos"
    },
    {
      title: "Objetivo 2: Implementar Skills",
      text: "Construir 5 Agent Skills siguiendo estándar agentskills.io",
      result: "✅ 5,590 LOC implementadas"
    },
    {
      title: "Objetivo 3: Evaluar Cobertura",
      text: "Experimento comparativo con métricas verificables",
      result: "✅ T3 ejecutado (100% cobertura)"
    },
    {
      title: "Objetivo 4: Contribuir al Ecosistema",
      text: "Publicar Skills open source con documentación completa",
      result: "✅ GitHub público + 35+ docs"
    }
  ];

  return (
    <div className="slide">
      <motion.h2
        initial={{ opacity: 0, x: -50 }}
        animate={{ opacity: 1, x: 0 }}
        transition={{ duration: 0.5 }}
      >
        Cumplimiento de Objetivos: 100% ✅
      </motion.h2>

      <div style={{ marginTop: '2rem' }}>
        {objectives.map((obj, index) => (
          <motion.div
            key={index}
            initial={{ opacity: 0, x: -50 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: 0.1 * (index + 1), duration: 0.5 }}
            style={{
              background: index === 0 ? 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)' : 'linear-gradient(135deg, #48bb78 0%, #38b2ac 100%)',
              padding: '1.5rem',
              borderRadius: '15px',
              marginBottom: '1rem',
              color: 'white'
            }}
          >
            <h3 style={{ color: 'white', marginBottom: '0.5rem', fontSize: '1.4rem' }}>
              {obj.title}
            </h3>
            <p style={{ color: 'rgba(255, 255, 255, 0.9)', marginBottom: '0.5rem', fontSize: '1.1rem' }}>
              {obj.text}
            </p>
            <p style={{ color: 'white', fontWeight: 'bold', fontSize: '1.2rem' }}>
              {obj.result}
            </p>
          </motion.div>
        ))}
      </div>
    </div>
  );
}

export default ObjectivesSlide;
