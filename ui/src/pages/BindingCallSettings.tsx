import { useId, useRef, useState, type FormEvent } from 'react';
import { Button, Input, Label, Text, Textarea, toast } from '@/coop-ui';
import { api, ApiError, type InferenceCallConfig, type ModelCatalogItem } from '@/lib/api';

const yamlLimit = 8192;
const fields = [
  { key: 'timeout_s', label: 'Timeout (seconds)', min: 0, max: 120, step: 'any' },
  { key: 'max_retries', label: 'Max retries', min: 0, max: 3, step: 1 },
  { key: 'max_concurrency', label: 'Max concurrency', min: 1, max: 256, step: 1 },
] as const;

function formValues(config: InferenceCallConfig | null | undefined) {
  return {
    timeout_s: config?.timeout_s?.toString() ?? '',
    max_retries: config?.max_retries?.toString() ?? '',
    max_concurrency: config?.max_concurrency?.toString() ?? '',
  };
}

interface BindingCallSettingsProps {
  model: ModelCatalogItem;
  disabled: boolean;
  onBusyChange: (busy: boolean) => void;
  onSaved: (config: InferenceCallConfig) => void;
}

export function BindingCallSettings({
  model, disabled, onBusyChange, onSaved,
}: BindingCallSettingsProps) {
  const id = useId();
  const yamlPanel = useRef<HTMLDetailsElement>(null);
  const [values, setValues] = useState(() => formValues(model.callConfig));
  const [yaml, setYaml] = useState('');
  const [operation, setOperation] = useState<'save' | 'load' | null>(null);

  async function save(e: FormEvent) {
    e.preventDefault();
    const config: InferenceCallConfig = {};
    for (const { key } of fields) {
      if (values[key] !== '') config[key] = Number(values[key]);
    }
    if (config.timeout_s === 0) {
      toast.error('Timeout must be greater than zero, or left blank.');
      return;
    }
    setOperation('save');
    onBusyChange(true);
    try {
      const { call_config } = await api.setBindingCallConfig(model.id, config);
      setValues(formValues(call_config));
      onSaved(call_config);
      toast.success('Saved call settings');
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to save call settings');
    } finally {
      setOperation(null);
      onBusyChange(false);
    }
  }

  async function loadYaml() {
    setOperation('load');
    onBusyChange(true);
    try {
      const { call_config } = await api.importBindingCallConfig(model.id, yaml, true);
      setValues(formValues(call_config));
      const panel = yamlPanel.current;
      if (panel) {
        panel.open = false;
        panel.querySelector('summary')?.focus();
      }
      toast.success('YAML loaded into the form. Save to apply it.');
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to load binding YAML');
    } finally {
      setOperation(null);
      onBusyChange(false);
    }
  }

  async function readYamlFile(file: File | undefined) {
    if (!file) return;
    if (file.size > yamlLimit) {
      toast.error('Binding YAML files must be 8 KiB or smaller.');
      return;
    }
    try {
      setYaml(await file.text());
    } catch {
      toast.error('Could not read the YAML file');
    }
  }

  if (!model.enabled) {
    return <Text size="SM">Enable this model before configuring its remote calls.</Text>;
  }

  return (
    <form onSubmit={save} className="space-y-3 border-t pt-4" aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`} className="text-sm font-semibold">Remote call settings</h3>
      <Text size="SM" id={`${id}-help`} className="text-muted-foreground">
        Leave a field blank to use the deployment default. Zero retries disables retries.
        The worker-wide concurrency cap still applies.
      </Text>
      <fieldset disabled={disabled || operation !== null} className="grid gap-3 sm:grid-cols-3">
        {fields.map(({ key, label, min, max, step }) => (
          <div className="space-y-1" key={key}>
            <Label htmlFor={`${id}-${key}`}>{label}</Label>
            <Input
              id={`${id}-${key}`}
              type="number"
              min={min}
              max={max}
              step={step}
              placeholder="Use default"
              aria-describedby={`${id}-help`}
              value={values[key]}
              onChange={(e) => setValues({ ...values, [key]: e.target.value })}
            />
          </div>
        ))}
      </fieldset>
      <details ref={yamlPanel} className="space-y-2 rounded-lg border p-3">
        <summary className="cursor-pointer text-sm font-medium">Import binding YAML</summary>
        <Label htmlFor={`${id}-file`}>Choose a YAML file</Label>
        <Input
          id={`${id}-file`}
          type="file"
          accept=".yaml,.yml,text/yaml,application/yaml"
          disabled={disabled || operation !== null}
          onChange={(e) => {
            const file = e.currentTarget.files?.[0];
            e.currentTarget.value = '';
            void readYamlFile(file);
          }}
        />
        <Label htmlFor={`${id}-yaml`}>Or paste YAML</Label>
        <Textarea
          id={`${id}-yaml`}
          rows={4}
          maxLength={yamlLimit}
          className="font-mono text-sm"
          placeholder={'call_config:\n  timeout_s: 10\n  max_retries: 1\n  max_concurrency: 4'}
          value={yaml}
          onChange={(e) => setYaml(e.target.value)}
          disabled={disabled || operation !== null}
        />
        <Button
          type="button"
          variant="outline"
          color="gray"
          size="sm"
          disabled={disabled || operation !== null || !yaml.trim()}
          loading={operation === 'load'}
          onClick={() => void loadYaml()}
        >
          Load into form
        </Button>
      </details>
      <div className="flex justify-end">
        <Button
          type="submit"
          color="indigo"
          size="sm"
          loading={operation === 'save'}
          disabled={disabled || operation !== null}
        >
          Save Call Settings
        </Button>
      </div>
    </form>
  );
}
