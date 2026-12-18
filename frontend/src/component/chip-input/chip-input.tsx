'use client';

import { useState } from 'react';
import { Autocomplete, TextField } from '@mui/material';

interface ChipInputProps {
  label: string;
  value: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  helperText?: string;
  error?: boolean;
  disabled?: boolean;
  suggestions?: string[];
}

function mergeUnique(existing: string[], incoming: string[]): string[] {
  const seen = new Set(existing.map((v) => v.toLowerCase()));
  const result = [...existing];
  for (const raw of incoming) {
    const trimmed = raw.trim();
    if (!trimmed) continue;
    const key = trimmed.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      result.push(trimmed);
    }
  }
  return result;
}

export function ChipInput({
  label,
  value,
  onChange,
  placeholder,
  helperText,
  error,
  disabled,
  suggestions = [],
}: ChipInputProps) {
  const [inputValue, setInputValue] = useState('');

  function commitText(raw: string) {
    const parts = raw.split(',').map((s) => s.trim()).filter(Boolean);
    if (parts.length > 0) {
      onChange(mergeUnique(value, parts));
    }
    setInputValue('');
  }

  return (
    <Autocomplete
      multiple
      freeSolo
      size="small"
      disabled={disabled}
      options={suggestions}
      value={value}
      inputValue={inputValue}
      onInputChange={(_, newInput, reason) => {
        if (reason === 'reset') {
          setInputValue('');
          return;
        }
        if (newInput.includes(',')) {
          commitText(newInput);
          return;
        }
        setInputValue(newInput);
      }}
      onChange={(_, newValue: unknown[]) => {
        const cleaned = mergeUnique([], newValue.map((v) => String(v)));
        onChange(cleaned);
      }}
      slotProps={{
        chip: {
          size: 'small',
          color: 'primary',
          variant: 'outlined',
        },
      }}
      renderInput={(params) => (
        <TextField
          {...params}
          label={label}
          placeholder={value.length === 0 ? placeholder : 'Add more...'}
          error={error}
          helperText={helperText}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && inputValue.trim()) {
              e.preventDefault();
              e.stopPropagation();
              commitText(inputValue);
            }
          }}
          onBlur={() => {
            if (inputValue.trim()) {
              commitText(inputValue);
            }
          }}
        />
      )}
    />
  );
}
