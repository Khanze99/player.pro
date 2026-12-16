import * as ImagePicker from 'expo-image-picker';

export async function pickProfilePhoto(
  onError: () => void,
): Promise<ImagePicker.ImagePickerAsset | null> {
  try {
    // Системный выбор одного фото работает и без доступа ко всей медиатеке.
    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ['images'],
      allowsEditing: true,
      aspect: [1, 1],
      quality: 0.9,
    });
    return result.canceled ? null : result.assets[0];
  } catch {
    onError();
    return null;
  }
}
