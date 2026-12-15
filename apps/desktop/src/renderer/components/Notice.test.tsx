// @vitest-environment jsdom
import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';

import { Notice } from './Notice';

it('announces errors as alerts and info as status', () => {
  render(
    <>
      <Notice tone="error">Błąd</Notice>
      <Notice tone="info">Zapisano</Notice>
    </>,
  );
  expect(screen.getByRole('alert')).toHaveTextContent('Błąd');
  expect(screen.getByRole('status')).toHaveTextContent('Zapisano');
});
