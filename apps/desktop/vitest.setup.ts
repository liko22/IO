import '@testing-library/jest-dom/vitest';
import { configure } from '@testing-library/react';

// `findBy…` waits up to 1 s by default, too little while engine-spawning tests load the CPU.
configure({ asyncUtilTimeout: 5_000 });
