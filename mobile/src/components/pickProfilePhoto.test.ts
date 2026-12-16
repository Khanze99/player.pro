import { expect, jest, test } from '@jest/globals';
import * as ImagePicker from 'expo-image-picker';

import { pickProfilePhoto } from './pickProfilePhoto';

jest.mock('expo-image-picker', () => ({
  launchImageLibraryAsync: jest.fn(),
  requestMediaLibraryPermissionsAsync: jest.fn(async () => ({ granted: false })),
}));

const launch = jest.mocked(ImagePicker.launchImageLibraryAsync);

test('открывает выбор фото сразу, даже без доступа ко всей галерее', async () => {
  const photo = { uri: 'file:///avatar.jpg', width: 256, height: 256 };
  launch.mockResolvedValueOnce({ canceled: false, assets: [photo] });
  const result = pickProfilePhoto(jest.fn());
  expect(launch).toHaveBeenCalledWith(expect.objectContaining({ aspect: [1, 1] }));
  expect(ImagePicker.requestMediaLibraryPermissionsAsync).not.toHaveBeenCalled();
  expect(await result).toEqual(photo);
});

test('отмена выбора не вызывает ошибку и не возвращает фото для загрузки', async () => {
  launch.mockResolvedValueOnce({ canceled: true, assets: null });
  const onError = jest.fn();
  expect(await pickProfilePhoto(onError)).toBeNull();
  expect(onError).not.toHaveBeenCalled();
});

test('сообщает об ошибке открытия галереи', async () => {
  launch.mockRejectedValueOnce(new Error('Picker unavailable'));
  const onError = jest.fn();
  expect(await pickProfilePhoto(onError)).toBeNull();
  expect(onError).toHaveBeenCalledTimes(1);
});
