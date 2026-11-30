import { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import './App.css';
import CoverSlide from './slides/CoverSlide';
import ObjectivesSlide from './slides/ObjectivesSlide';
import ArchitectureSlide from './slides/ArchitectureSlide';
import MetricsSlide from './slides/MetricsSlide';
import DeploymentSlide from './slides/DeploymentSlide';
import ResultsSlide from './slides/ResultsSlide';
import ConclusionsSlide from './slides/ConclusionsSlide';

const slides = [
  { id: 0, component: CoverSlide, title: 'Portada' },
  { id: 1, component: ObjectivesSlide, title: 'Objetivos y Problema' },
  { id: 2, component: ArchitectureSlide, title: 'Solución: 5 Agent Skills' },
  { id: 3, component: MetricsSlide, title: 'Métricas y Resultados' },
  { id: 4, component: DeploymentSlide, title: 'Despliegue AWS' },
  { id: 5, component: ResultsSlide, title: 'Comparación con Estado del Arte' },
  { id: 6, component: ConclusionsSlide, title: 'Conclusiones' }
];

function App() {
  const [currentSlide, setCurrentSlide] = useState(0);
  const [direction, setDirection] = useState(0);

  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'ArrowRight' || e.key === ' ') {
        nextSlide();
      } else if (e.key === 'ArrowLeft') {
        prevSlide();
      } else if (e.key === 'Home') {
        setCurrentSlide(0);
      } else if (e.key === 'End') {
        setCurrentSlide(slides.length - 1);
      } else if (e.key >= '1' && e.key <= '7') {
        setCurrentSlide(parseInt(e.key) - 1);
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [currentSlide]);

  const nextSlide = () => {
    if (currentSlide < slides.length - 1) {
      setDirection(1);
      setCurrentSlide(prev => prev + 1);
    }
  };

  const prevSlide = () => {
    if (currentSlide > 0) {
      setDirection(-1);
      setCurrentSlide(prev => prev - 1);
    }
  };

  const CurrentSlideComponent = slides[currentSlide].component;

  const slideVariants = {
    enter: (direction) => ({
      x: direction > 0 ? 1000 : -1000,
      opacity: 0
    }),
    center: {
      x: 0,
      opacity: 1
    },
    exit: (direction) => ({
      x: direction < 0 ? 1000 : -1000,
      opacity: 0
    })
  };

  return (
    <div className="presentation">
      <AnimatePresence mode="wait" custom={direction}>
        <motion.div
          key={currentSlide}
          custom={direction}
          variants={slideVariants}
          initial="enter"
          animate="center"
          exit="exit"
          transition={{
            x: { type: "spring", stiffness: 300, damping: 30 },
            opacity: { duration: 0.2 }
          }}
          className="slide-container"
        >
          <CurrentSlideComponent />
        </motion.div>
      </AnimatePresence>

      {/* Navigation */}
      <div className="navigation">
        <button onClick={prevSlide} disabled={currentSlide === 0}>
          ←
        </button>
        <div className="slide-counter">
          {currentSlide + 1} / {slides.length}
        </div>
        <button onClick={nextSlide} disabled={currentSlide === slides.length - 1}>
          →
        </button>
      </div>

      {/* Progress bar */}
      <div className="progress-bar">
        <motion.div
          className="progress-fill"
          initial={{ width: 0 }}
          animate={{ width: `${((currentSlide + 1) / slides.length) * 100}%` }}
          transition={{ duration: 0.3 }}
        />
      </div>

      {/* Slide indicators */}
      <div className="slide-indicators">
        {slides.map((slide, index) => (
          <button
            key={slide.id}
            className={`indicator ${index === currentSlide ? 'active' : ''}`}
            onClick={() => setCurrentSlide(index)}
            title={slide.title}
          />
        ))}
      </div>
    </div>
  );
}

export default App;
