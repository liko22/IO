/**
 * Native file dialogs. The renderer only names a file *kind*; which extensions that allows is
 * decided here, so a compromised renderer can't widen the filter. Pure, so it's unit-testable.
 */
import type { OpenDialogOptions, SaveDialogOptions } from 'electron';

import type { FileKind, OpenFileRequest, SaveKind, SaveTextRequest } from '../shared/ipc';

/** Accepted input formats (TODO.md E5.2) and reporter photo formats (E5.5). */
export const FILE_KINDS: Readonly<Record<FileKind, readonly string[]>> = {
  media: ['mp4', 'mov', 'mp3'],
  image: ['jpg', 'jpeg', 'png'],
};

export function buildOpenDialogOptions(request: OpenFileRequest): OpenDialogOptions {
  return {
    title: request.title,
    properties: ['openFile', 'dontAddToRecent'],
    filters: [{ name: request.filterName, extensions: [...FILE_KINDS[request.kind]] }],
  };
}

/** Text files the renderer may save (E4.4: recovery codes). */
export const SAVE_KINDS: Readonly<Record<SaveKind, readonly string[]>> = {
  recoveryCodes: ['txt'],
};

export function buildSaveDialogOptions(request: SaveTextRequest): SaveDialogOptions {
  return {
    title: request.title,
    defaultPath: request.defaultName,
    properties: ['showOverwriteConfirmation', 'dontAddToRecent'],
    filters: [{ name: request.filterName, extensions: [...SAVE_KINDS[request.kind]] }],
  };
}
