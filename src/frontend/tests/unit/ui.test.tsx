import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ApiError } from '../../src/api/client';
import { EmptyState, ErrorNote, KpiCard, Modal, Placeholder } from '../../src/components/ui';

describe('shared UI states', () => {
  it('EmptyState shows its title, body and action', async () => {
    const onClick = vi.fn();
    render(<EmptyState title="No campaigns yet" body="Start a test" action={<button onClick={onClick}>New test</button>} />);
    expect(screen.getByText('No campaigns yet')).toBeInTheDocument();
    expect(screen.getByText('Start a test')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'New test' }));
    expect(onClick).toHaveBeenCalled();
  });

  it('Placeholder marks the feature as a placeholder', () => {
    render(<Placeholder title="Soon" body="Not in the backend yet." />);
    expect(screen.getByText('placeholder')).toBeInTheDocument();
  });

  it('ErrorNote renders nothing without an error', () => {
    const { container } = render(<ErrorNote error={undefined} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('ErrorNote shows the code and message of an API error', () => {
    render(<ErrorNote error={new ApiError(422, 'VALIDATION_ERROR', 'path must start with /')} prefix="Create failed" />);
    expect(screen.getByText('Create failed: VALIDATION_ERROR: path must start with /')).toBeInTheDocument();
  });

  it('ErrorNote explains an offline coordinator in plain words', () => {
    render(<ErrorNote error={new ApiError(503, 'HTTP_503', 'Service Unavailable')} />);
    expect(screen.getByText('The coordinator is not reachable.')).toBeInTheDocument();
  });

  it('KpiCard shows value, unit and the direction of a delta', () => {
    const { rerender } = render(<KpiCard label="p95" value="42" unit="ms" delta="+5%" />);
    expect(screen.getByText('42')).toBeInTheDocument();
    expect(screen.getByText('ms')).toBeInTheDocument();
    expect(screen.getByText(/▲/)).toHaveTextContent('▲ 5%');
    rerender(<KpiCard label="p95" value="42" delta="-3%" mock />);
    expect(screen.getByText(/▼/)).toHaveTextContent('▼ 3%');
    expect(screen.getByText('mock')).toBeInTheDocument();
  });

  it('Modal closes on a backdrop click but not on a click inside', async () => {
    const onClose = vi.fn();
    render(<Modal onClose={onClose}><p>Really stop?</p></Modal>);
    await userEvent.click(screen.getByText('Really stop?'));
    expect(onClose).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('dialog').parentElement!);
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
