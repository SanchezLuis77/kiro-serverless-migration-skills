import { motion } from 'framer-motion';

function DeploymentSlide() {
  const deployedResources = [
    { name: 'VPC + Subnets', status: 'Desplegado', id: 'vpc-054c88795536d72af' },
    { name: 'API Gateway', status: 'Desplegado', id: 'https://onkgpc56wh.execute-api.us-east-1.amazonaws.com/prod' },
    { name: 'Lambda Functions', status: 'Desplegadas', id: '5 funciones (29 endpoints)' },
    { name: 'DynamoDB Tables', status: 'Desplegado', id: 'taller-token-blacklist (TTL 24h)' },
    { name: 'S3 Buckets', status: 'Desplegado', id: 'taller-uploads-dev' }
  ];

  const stacks = [
    { name: 'kiro-migration-vpc', status: 'CREATE_COMPLETE', resources: '~15' },
    { name: 'kiro-migration-s3', status: 'CREATE_COMPLETE', resources: '3' },
    { name: 'kiro-migration-authorizer', status: 'CREATE_COMPLETE', resources: '5' },
    { name: 'kiro-migration-api-complete', status: 'CREATE_COMPLETE', resources: '8' }
  ];

  return (
    <div className="slide">
      <motion.h2
        initial={{ opacity: 0, y: -30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5 }}
      >
        Despliegue AWS: Infraestructura Funcional ✅
      </motion.h2>

      <div className="grid grid-2" style={{ marginTop: '2rem', gap: '2rem' }}>
        <motion.div
          initial={{ opacity: 0, x: -50 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ delay: 0.2, duration: 0.5 }}
        >
          <h3 style={{ marginBottom: '1rem' }}>Stacks CloudFormation</h3>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.8rem' }}>
            {stacks.map((stack, index) => (
              <motion.div
                key={index}
                initial={{ opacity: 0, x: -30 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: 0.1 * index + 0.4, duration: 0.4 }}
                style={{
                  background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
                  padding: '1rem',
                  borderRadius: '10px',
                  color: 'white'
                }}
              >
                <p style={{ fontSize: '1.1rem', fontWeight: 'bold', marginBottom: '0.3rem', color: 'white' }}>
                  {stack.name}
                </p>
                <p style={{ fontSize: '0.95rem', color: 'rgba(255,255,255,0.9)' }}>
                  Status: <span style={{ color: '#48bb78', fontWeight: 'bold' }}>{stack.status}</span>
                </p>
                <p style={{ fontSize: '0.95rem', color: 'rgba(255,255,255,0.9)' }}>
                  Recursos: {stack.resources}
                </p>
              </motion.div>
            ))}
          </div>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, x: 50 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ delay: 0.4, duration: 0.5 }}
        >
          <h3 style={{ marginBottom: '1rem' }}>Recursos Desplegados</h3>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.8rem' }}>
            {deployedResources.map((resource, index) => (
              <motion.div
                key={index}
                initial={{ opacity: 0, x: 30 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: 0.1 * index + 0.6, duration: 0.4 }}
                style={{
                  background: 'linear-gradient(135deg, #48bb78 0%, #38b2ac 100%)',
                  padding: '1rem',
                  borderRadius: '10px',
                  color: 'white'
                }}
              >
                <p style={{ fontSize: '1.1rem', fontWeight: 'bold', marginBottom: '0.3rem', color: 'white' }}>
                  {resource.name}
                </p>
                <p style={{ fontSize: '0.9rem', color: 'rgba(255,255,255,0.9)', wordBreak: 'break-all' }}>
                  {resource.id}
                </p>
              </motion.div>
            ))}
          </div>
        </motion.div>
      </div>

      <motion.div
        initial={{ opacity: 0, y: 30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 1.2, duration: 0.5 }}
        style={{
          marginTop: '2rem',
          display: 'grid',
          gridTemplateColumns: 'repeat(3, 1fr)',
          gap: '1.5rem'
        }}
      >
        <div style={{
          background: 'linear-gradient(135deg, #f093fb 0%, #f5576c 100%)',
          padding: '1.5rem',
          borderRadius: '15px',
          textAlign: 'center',
          color: 'white'
        }}>
          <p style={{ fontSize: '3rem', fontWeight: 'bold', marginBottom: '0.5rem', color: 'white' }}>16 min</p>
          <p style={{ fontSize: '1.1rem', color: 'white' }}>Tiempo de despliegue</p>
        </div>
        <div style={{
          background: 'linear-gradient(135deg, #fa709a 0%, #fee140 100%)',
          padding: '1.5rem',
          borderRadius: '15px',
          textAlign: 'center',
          color: 'white'
        }}>
          <p style={{ fontSize: '3rem', fontWeight: 'bold', marginBottom: '0.5rem', color: 'white' }}>20 min</p>
          <p style={{ fontSize: '1.1rem', color: 'white' }}>Re-despliegue automatizado</p>
        </div>
        <div style={{
          background: 'linear-gradient(135deg, #30cfd0 0%, #330867 100%)',
          padding: '1.5rem',
          borderRadius: '15px',
          textAlign: 'center',
          color: 'white'
        }}>
          <p style={{ fontSize: '3rem', fontWeight: 'bold', marginBottom: '0.5rem', color: 'white' }}>$0/día</p>
          <p style={{ fontSize: '1.1rem', color: 'white' }}>Costo actual (limpiado)</p>
        </div>
      </motion.div>
    </div>
  );
}

export default DeploymentSlide;
