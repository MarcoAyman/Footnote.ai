import { setupServer } from 'msw/node';
import { handlers } from './handlers';

/** Vitest: the same placeholder handlers in Node. */
export const server = setupServer(...handlers);
