import {
  FieldError,
  Input,
  Label,
  Text,
  TextField,
  type TextFieldProps,
} from 'react-aria-components';

export interface FormFieldProps extends Omit<
  TextFieldProps,
  'children' | 'isInvalid' | 'validationBehavior' | 'validate'
> {
  /** Translated label text. */
  label: string;
  /** Translated error message. When set, the field is invalid and the input points at it. */
  error?: string | undefined;
  /** Translated hint shown under the input. */
  description?: string | undefined;
}

/**
 * Label + input + hint + error, wired for assistive tech: the input gets `aria-invalid` and
 * `aria-describedby` → hint and error. Validation itself happens elsewhere (engine codes → i18n).
 */
export function FormField({ label, error, description, ...props }: FormFieldProps) {
  return (
    <TextField
      {...props}
      className="field"
      isInvalid={error !== undefined && error !== ''}
      validationBehavior="aria"
    >
      <Label>{label}</Label>
      <Input />
      {description && <Text slot="description">{description}</Text>}
      <FieldError className="field-error">{error}</FieldError>
    </TextField>
  );
}
