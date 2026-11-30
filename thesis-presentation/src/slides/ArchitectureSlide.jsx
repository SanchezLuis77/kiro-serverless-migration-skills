import { motion } from 'framer-motion';

function ArchitectureSlide() {
  const skills = [
    {
      number: "01",
      name: "Analizador de Monolito",
      loc: "2,708",
      function: "AST analysis + 7 anti-patterns",
      color: "#667eea"
    },
    {
      number: "02",
      name: "Migrador de Persistencia",
      loc: "743",
      function: "VPC + RDS Aurora + RDS Proxy",
      color: "#764ba2"
    },
    {
      number: "03",
      name: "Orquestador Strangler Fig",
      loc: "655",
      function: "API Gateway + Authorizer + DynamoDB",
      color: "#48bb78"
    },
    {
      number: "04",
      name: "Migrador de Uploads",
      loc: "828",
      function: "S3 + Lambda presigned URLs",
      color: "#38b2ac"
    },
    {
      number: "05",
      name: "Validador de Infraestructura",
      loc: "656",
      function: "Validación templates + cobertura",
      color: "#ed8936"
    }
  ];

  return (
    <div className="slide">
      <motion.h2
        initial={{ opacity: 0, y: -30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5 }}
      >
        Solución: 5 Agent Skills
      </motion.h2>

      <motion.p
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.2, duration: 0.5 }}
        style={{ fontSize: '1.4rem', marginBottom: '2rem', color: '#4a5568' }}
      >
        <strong>Total:</strong> 5,590 LOC | <strong>Tiempo:</strong> 11.5 horas | <strong>Cobertura:</strong> 100%
      </motion.p>

      <div className="grid grid-2" style={{ gap: '1.5rem' }}>
        {skills.map((skill, index) => (
          <motion.div
            key={index}
            initial={{ opacity: 0, scale: 0.8 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ delay: 0.1 * (index + 1), duration: 0.5 }}
            style={{
              background: `linear-gradient(135deg, ${skill.color} 0%, ${skill.color}dd 100%)`,
              padding: '1.5rem',
              borderRadius: '15px',
              color: 'white',
              position: 'relative',
              overflow: 'hidden'
            }}
          >
            <div style={{
              position: 'absolute',
              top: '-10px',
              right: '-10px',
              fontSize: '5rem',
              fontWeight: 'bold',
              opacity: 0.1
            }}>
              {skill.number}
            </div>
            <h3 style={{ color: 'white', marginBottom: '0.8rem', fontSize: '1.4rem' }}>
              Skill {skill.number}: {skill.name}
            </h3>
            <p style={{ color: 'rgba(255, 255, 255, 0.95)', marginBottom: '0.5rem', fontSize: '1.1rem' }}>
              <strong>Función:</strong> {skill.function}
            </p>
            <p style={{ color: 'rgba(255, 255, 255, 0.95)', fontSize: '1.1rem' }}>
              <strong>LOC:</strong> {skill.loc}
            </p>
          </motion.div>
        ))}
      </div>

      <motion.div
        initial={{ opacity: 0, y: 30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 0.8, duration: 0.5 }}
        style={{
          marginTop: '2rem',
          padding: '1.5rem',
          background: 'linear-gradient(135deg, #f093fb 0%, #f5576c 100%)',
          borderRadius: '15px',
          color: 'white',
          textAlign: 'center'
        }}
      >
        <p style={{ fontSize: '1.3rem', color: 'white' }}>
          ✅ <strong>3/3 Gaps Críticos Resueltos:</strong> Connection pooling (RDS Proxy) | Local filesystem (S3) | Token blacklist (DynamoDB)
        </p>
      </motion.div>
    </div>
  );
}

export default ArchitectureSlide;
