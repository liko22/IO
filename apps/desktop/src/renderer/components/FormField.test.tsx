// @vitest-environment jsdom
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';

import { FormField } from './FormField';

function describedBy(el: HTMLElement): string[] {
  return (el.getAttribute('aria-describedby') ?? '')
    .split(' ')
    .filter(Boolean)
    .map((id) => document.getElementById(id)?.textContent ?? `<missing #${id}>`);
}

it('labels the input and wires the error and hint through aria-describedby', () => {
  render(<FormField label="Login" description="Od 3 znaków" error="Login jest zajęty." />);
  const input = screen.getByRole('textbox', { name: 'Login' });
  expect(input).toHaveAttribute('aria-invalid', 'true');
  expect(describedBy(input)).toEqual(expect.arrayContaining(['Od 3 znaków', 'Login jest zajęty.']));
  expect(input).toHaveAccessibleDescription(/Login jest zajęty\./);
});

it('is valid and describes only the hint when there is no error', () => {
  render(<FormField label="Login" description="Od 3 znaków" error="" />);
  const input = screen.getByRole('textbox', { name: 'Login' });
  expect(input).not.toHaveAttribute('aria-invalid');
  expect(describedBy(input)).toEqual(['Od 3 znaków']);
  expect(screen.queryByText('Login jest zajęty.')).not.toBeInTheDocument();
});

it('passes input props through and reports changes', async () => {
  const onChange = vi.fn();
  render(
    <FormField label="Hasło" type="password" autoComplete="new-password" onChange={onChange} />,
  );
  const input = screen.getByLabelText('Hasło');
  expect(input).toHaveAttribute('type', 'password');
  expect(input).toHaveAttribute('autocomplete', 'new-password');
  await userEvent.type(input, 'ab');
  expect(onChange).toHaveBeenLastCalledWith('ab');
});
