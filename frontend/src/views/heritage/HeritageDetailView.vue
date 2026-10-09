<script setup lang="ts">
import { intlLocale } from '@/i18n/locale'
import LicenseBadge from '@/components/common/LicenseBadge.vue';
import { ref, onMounted, computed } from 'vue';
import { useRoute } from 'vue-router';
import { useCityPath } from '@/composables/useCityPath';
import api from '@/services/api';
import { resolveMediaUrl } from '@/utils/apiUrl';
import { extractApiError } from '@/utils/apiError';
import { parsePoint } from '@/utils/geo';
import { useScormDownload } from '@/composables/useScormDownload';
import type { HeritageItem } from '@/types/heritage';
import AnnotationList from '@/components/annotations/AnnotationList.vue';
import LomEditor from '@/components/education/LomEditor.vue';
import QuizEditor from '@/components/education/QuizEditor.vue';
import BaseSpinner from '@/components/common/BaseSpinner.vue';
import { useAuthStore } from '@/stores/auth';
import { useCityStore } from '@/stores/city';
import { useLomLabels } from '@/composables/useLomLabels';
import LocationPickerMap from '@/components/map/LocationPickerMap.vue';
import ItemSummaries from '@/components/ai/ItemSummaries.vue';
import AiBadge from '@/components/ai/AiBadge.vue';
import { useI18n } from 'vue-i18n';
import { trackHeritageItemViewed } from '@/composables/useLearningTracker';
// V3 Fase 3: "Pregúntale al patrimonio" drawer.
import AskHeritageLauncher from '@/components/ask/AskHeritageLauncher.vue';
import { mediaAlt } from '@/utils/mediaAlt';

const { t, te, locale } = useI18n();
// Shared LOM vocab translator (aliased to keep the template's translateLom calls).
const { lom: translateLom } = useLomLabels();
const route = useRoute();
const authStore = useAuthStore();
const { cityPath } = useCityPath();

// Education authors (teachers, curators of any city via a CityRole grant,
// staff) author the educational (LOM) layer inline, AI assists included.
const canEditLom = computed(() => authStore.isEducationAuthor);
const lomEditing = ref(false);
// The item's shared assessment bank (LOM questions) — edited on demand.
const quizBankOpen = ref(false);

interface ViewableResource {
    type: 'video' | 'audio' | 'image' | 'document';
    url: string;
    id: string;
    title?: string;
  mimeType?: string;
  text_content?: string;
  /** Images only: what the <img> announces (alt_text → caption → generic). */
  alt?: string;
}

const item = ref<HeritageItem | null>(null);
const loading = ref(true);
const zoom = ref(15);
const cityStore = useCityStore();
const center = ref<[number, number]>(cityStore.mapCenter ?? [-1.67, -78.65]);

type RelationTargetType = 'media' | 'item' | 'url';

const relationTargetType = ref<RelationTargetType>('media');
const relationKind = ref('is_similar_to');
const relationTargetMediaId = ref<string>('');
const relationTargetHeritageItemId = ref<string>('');
const relationTargetUrl = ref<string>('');
const relationDescription = ref<string>('');
const relationSaving = ref(false);
const relationError = ref<string | null>(null);

const { downloadingId: scormDownloadingId, error: scormError, downloadScorm: fetchScorm } = useScormDownload();
const scormDownloading = computed(() => scormDownloadingId.value !== null);

// Media Viewer State
const activeMedia = ref<ViewableResource | null>(null);

const educationalEntries = computed(() => {
  const educational = item.value?.lom_metadata?.educational;
  if (!educational) return [];
  if (Array.isArray(educational)) {
      return educational;
  }
  return [educational]; 
});

const rightsMetadata = computed(() => {
    return item.value?.lom_metadata?.rights;
});

const createdAtLabel = computed(() => {
  const raw = item.value?.created_at;
  if (!raw) return '';
  const date = new Date(raw);
  const localeCode = intlLocale(locale.value);
  return date.toLocaleDateString(localeCode, { year: 'numeric', month: 'long', day: 'numeric' });
});

const getResourceType = computed(() => {
    if (!item.value) return null;
    const educational = item.value.lom_metadata?.educational;
    if (!educational) return null;
    if (Array.isArray(educational)) {
        return educational[0]?.learning_resource_type ?? null;
    }
    return educational.learning_resource_type || null;
});

// Resolve media URLs via the shared, env-driven helper (no hardcoded host).
const resolveUrl = (url: string) => resolveMediaUrl(url);

// Aggregate all media into a uniform list
const allMedia = computed<ViewableResource[]>(() => {
    if (!item.value) return [];
    
    const media: ViewableResource[] = [];
    const imageFallback = t('a11y.altText.imageOf', { title: item.value.title });

     if (item.value.main_image) {
      media.push({ type: 'image', url: item.value.main_image.file, id: item.value.main_image.id, title: item.value.main_image.caption || t('heritage.detail.mediaTitles.mainImage'), mimeType: item.value.main_image.mime_type, alt: mediaAlt(item.value.main_image, imageFallback) });
    }
    
    if (item.value.video) {
      item.value.video.forEach(v => media.push({ type: 'video', url: v.file, id: v.id, title: t('heritage.detail.mediaTitles.video'), mimeType: v.mime_type }));
    }
    if (item.value.audio) {
      item.value.audio.forEach(a => media.push({ type: 'audio', url: a.file, id: a.id, title: t('heritage.detail.mediaTitles.audio'), mimeType: a.mime_type }));
    }
    if (item.value.images) {
      item.value.images.forEach(i => media.push({ type: 'image', url: i.file, id: i.id, title: i.caption || t('heritage.detail.mediaTitles.image'), mimeType: i.mime_type, alt: mediaAlt(i, imageFallback) }));
    }
    if (item.value.documents) {
      item.value.documents.forEach(d => {
        const isText = (d.mime_type || '').startsWith('text/');
        media.push({
        type: 'document',
        url: d.file,
        id: d.id,
        title: isText ? t('heritage.detail.mediaTitles.text') : t('heritage.detail.mediaTitles.document'),
        mimeType: d.mime_type,
        text_content: d.text_content,
        });
      });
    }
    
    // Add primary image if no images in list but primary exists (edge case)
    if (media.filter(m => m.type === 'image').length === 0 && item.value.primary_image) {
      media.push({ type: 'image', url: item.value.primary_image, id: 'primary', title: t('heritage.detail.mediaTitles.cover'), alt: imageFallback });
    }

    // Reorder based on Learning Resource Type
    const resourceType = getResourceType.value;
    if (resourceType === 'narrative_text' || resourceType === 'report' || resourceType === 'questionnaire') {
        // Prioritize documents
        media.sort((a, b) => {
             const aIsDoc = a.type === 'document';
             const bIsDoc = b.type === 'document';
             if (aIsDoc && !bIsDoc) return -1;
             if (!aIsDoc && bIsDoc) return 1;
             return 0;
        });
    }

    return media;
});

const existingLomRelations = computed(() => {
  return item.value?.lom_metadata?.relations ?? [];
});

const selectableTargetMedia = computed(() => {
  const activeId = activeMedia.value?.id;
  return allMedia.value.filter(m => m.id && m.id !== activeId);
});

const relationKindOptions = [
  { value: 'is_similar_to', labelKey: 'heritage.detail.relationKinds.is_similar_to' },
  { value: 'is_part_of', labelKey: 'heritage.detail.relationKinds.is_part_of' },
  { value: 'has_part', labelKey: 'heritage.detail.relationKinds.has_part' },
  { value: 'is_version_of', labelKey: 'heritage.detail.relationKinds.is_version_of' },
  { value: 'has_version', labelKey: 'heritage.detail.relationKinds.has_version' },
  { value: 'is_format_of', labelKey: 'heritage.detail.relationKinds.is_format_of' },
  { value: 'has_format', labelKey: 'heritage.detail.relationKinds.has_format' },
  { value: 'references', labelKey: 'heritage.detail.relationKinds.references' },
  { value: 'is_referenced_by', labelKey: 'heritage.detail.relationKinds.is_referenced_by' },
  { value: 'requires', labelKey: 'heritage.detail.relationKinds.requires' },
  { value: 'is_required_by', labelKey: 'heritage.detail.relationKinds.is_required_by' },
];

const resolveMediaLabel = (mediaId: string) => {
  const media = allMedia.value.find(m => m.id === mediaId);
  return media?.title || mediaId;
};

const createLomRelation = async () => {
  relationError.value = null;
  if (!item.value?.lom_metadata?.id) {
    relationError.value = t('heritage.detail.relationsMissingLom');
    return;
  }

  const payload: Record<string, any> = {
    lom_general: item.value.lom_metadata.id,
    kind: relationKind.value,
    description: relationDescription.value || '',
  };

  if (relationTargetType.value === 'media') {
    if (!relationTargetMediaId.value) {
      relationError.value = t('heritage.detail.relationsSelectTarget');
      return;
    }
    payload.target_media_file = relationTargetMediaId.value;
  } else if (relationTargetType.value === 'item') {
    if (!relationTargetHeritageItemId.value) {
      relationError.value = t('heritage.detail.relationsSelectTarget');
      return;
    }
    payload.target_heritage_item = relationTargetHeritageItemId.value;
  } else {
    if (!relationTargetUrl.value) {
      relationError.value = t('heritage.detail.relationsSelectTarget');
      return;
    }
    payload.target_url = relationTargetUrl.value;
  }

  try {
    relationSaving.value = true;
    await api.post('/lom-relations/', payload);
    relationTargetMediaId.value = '';
    relationTargetHeritageItemId.value = '';
    relationTargetUrl.value = '';
    relationDescription.value = '';
    await fetchHeritageItem();
  } catch (e) {
    relationError.value = extractApiError(e, t('heritage.detail.relationsSaveError'));
  } finally {
    relationSaving.value = false;
  }
};

const downloadScorm = () => {
  if (item.value?.id) fetchScorm(String(item.value.id), item.value.title);
};

// Directions in the user's maps app (parsePoint accepts GeoJSON or WKT → [lat, lng]).
const directionsUrl = computed(() => {
  const point = parsePoint(item.value?.location);
  if (!point) return null;
  const [lat, lng] = point;
  return `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`;
});

const selectMedia = (media: ViewableResource) => {
    activeMedia.value = media;
};

let trackedItemId: unknown = null;
const fetchHeritageItem = async () => {
  const id = route.params.id;
  try {
    loading.value = true;
    const response = await api.get(`/heritage-items/${id}/`);
    item.value = response.data;
    // Research: only recorded for consenting study participants (no-op otherwise).
    if (item.value && trackedItemId !== id) {
      trackedItemId = id;
      trackHeritageItemViewed(item.value);
    }
    if (item.value && item.value.location && item.value.location.coordinates) {
        center.value = [item.value.location.coordinates[1], item.value.location.coordinates[0]];
    }
    // Set initial active media
    if (allMedia.value.length > 0) {
        activeMedia.value = allMedia.value[0] || null;
    }
  } catch (error) {
    console.error('Error fetching heritage item:', error);
  } finally {
    loading.value = false;
  }
};

const onLomSaved = async () => {
  lomEditing.value = false;
  await fetchHeritageItem();
};

onMounted(fetchHeritageItem);
</script>

<template>
  <div class="min-h-screen bg-neutral-50 pb-20">
    <!-- Loading State -->
    <div v-if="loading" class="flex justify-center items-center h-screen">
      <div class="relative">
        <div class="absolute inset-0 bg-primary-200 blur-xl opacity-50 rounded-full animate-pulse"></div>
        <BaseSpinner class="relative h-12 w-12 text-primary-600" />
      </div>
    </div>

    <div v-else-if="item">
      <!-- Header Section (Title & Meta) -->
      <div class="bg-white border-b border-gray-100 pt-8 pb-6 px-4 md:px-6">
         <div class="max-w-7xl mx-auto">
             <div class="flex flex-wrap gap-3 mb-4">
                <span class="px-3 py-1 rounded-full bg-primary-100 text-primary-700 text-xs font-bold uppercase tracking-wide">
                  {{ item.heritage_type.name }}
                </span>
                <span class="px-3 py-1 rounded-full bg-neutral-100 text-neutral-600 text-xs font-bold uppercase tracking-wide">
                  {{ item.heritage_category.name }}
                </span>
                <span v-if="getResourceType" class="px-3 py-1 rounded-full bg-secondary-100 text-secondary-700 text-xs font-bold uppercase tracking-wide">
                   {{ translateLom('resource_type', getResourceType) }}
                </span>
                <!-- B1: free-form tags — deep-link into Explore filtered by the tag -->
                <router-link
                  v-for="tag in item.tags || []"
                  :key="tag"
                  :to="{ path: cityPath('/explore'), query: { tag } }"
                  class="px-3 py-1 rounded-full bg-gray-100 text-gray-600 text-xs font-bold tracking-wide hover:bg-gray-200"
                >
                  #{{ tag }}
                </router-link>
             </div>
             
             <h1 class="font-display text-3xl md:text-5xl font-bold text-gray-900 mb-2">
                {{ item.title }}
             </h1>
             
             <div class="flex items-center text-gray-500 text-sm md:text-base font-medium mt-2">
                <svg class="w-4 h-4 mr-1.5 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17.657 16.657L13.414 20.9a1.998 1.998 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0z"></path>
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 11a3 3 0 11-6 0 3 3 0 016 0z"></path>
                </svg>
                {{ item.parish?.name || t('heritage.detail.unknownLocation') }}
                <span v-if="item.address" class="mx-2 text-gray-300" aria-hidden="true">•</span>
                <span v-if="item.address">{{ item.address }}</span>
             </div>
             <!-- V3 Fase 3: ask the city's heritage (grounded on its published items). -->
             <div v-if="item.status === 'published' && item.city?.slug" class="mt-4">
                <AskHeritageLauncher :city-slug="item.city.slug" :city-name="item.city.name" />
             </div>
         </div>
      </div>

      <!-- Main Resource Viewer Section -->
      <div class="bg-neutral-900 w-full py-8 text-white relative">
          <div class="max-w-5xl mx-auto px-4 md:px-6">
              
              <!-- Viewer Container -->
              <div v-if="activeMedia" class="w-full aspect-video md:aspect-[21/9] lg:aspect-[16/9] max-h-[70vh] bg-black rounded-xl overflow-hidden shadow-2xl relative flex items-center justify-center border border-neutral-800">
                  
                  <!-- Video Render -->
                  <video v-if="activeMedia.type === 'video'" :src="resolveUrl(activeMedia.url)" controls class="w-full h-full object-contain"></video>
                  
                  <!-- Audio Render -->
                  <div v-else-if="activeMedia.type === 'audio'" class="w-full h-full flex flex-col items-center justify-center p-8 bg-gradient-to-br from-neutral-800 to-neutral-900 relative">
                       <!-- Abstract Background or Cover -->
                       <div class="absolute inset-0 opacity-20 bg-[url('/img/audio-pattern.svg')] bg-cover"></div>
                       <div class="z-10 text-center w-full max-w-md">
                           <div class="w-24 h-24 mx-auto bg-primary-500 rounded-full flex items-center justify-center mb-6 shadow-lg animate-pulse-slow">
                               <svg class="w-10 h-10 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15.536 8.464a5 5 0 010 7.072m2.828-9.9a9 9 0 010 12.728M5.586 15H4a1 1 0 01-1-1v-4a1 1 0 011-1h1.586l4.707-4.707C10.923 3.663 12 4.109 12 5v14c0 .891-1.077 1.337-1.707.707L5.586 15z"></path></svg>
                           </div>
                           <h3 class="text-xl font-bold mb-4">{{ activeMedia.title }}</h3>
                           <audio :src="resolveUrl(activeMedia.url)" controls class="w-full"></audio>
                       </div>
                  </div>
                  
                  <!-- Image Render -->
                  <div v-else-if="activeMedia.type === 'image'" class="w-full h-full relative">
                      <img :src="resolveUrl(activeMedia.url)" class="w-full h-full object-contain" :alt="activeMedia.alt || activeMedia.title" data-testid="viewer-image">
                  </div>
                  
                  <!-- Document/Text Render -->
                  <div v-else-if="activeMedia.type === 'document'" class="w-full h-full bg-neutral-800 flex flex-col">
                      <!-- Text Content (Prioritize over file) -->
                      <div v-if="activeMedia.text_content" class="w-full h-full bg-white p-8 overflow-y-auto prose max-w-none text-gray-800">
                           <h3 v-if="activeMedia.title" class="text-xl font-bold mb-4 border-b pb-2">{{ activeMedia.title }}</h3>
                           <div class="whitespace-pre-wrap font-serif text-lg leading-relaxed">{{ activeMedia.text_content }}</div>
                      </div>

                      <!-- PDF Viewer (iframe) -->
                      <iframe
                        v-else-if="activeMedia.mimeType === 'application/pdf' || (activeMedia.url && activeMedia.url.toLowerCase().endsWith('.pdf')) || (activeMedia.mimeType || '').startsWith('text/')"
                        :src="resolveUrl(activeMedia.url)"
                        class="w-full h-full bg-white"
                        :title="activeMedia.title || t('heritage.detail.document')"
                      ></iframe>

                      <!-- Fallback for other documents -->
                      <div v-else class="w-full h-full flex flex-col items-center justify-center p-4">
                        <svg class="w-16 h-16 text-gray-400 mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"></path></svg>
                        <h3 class="text-lg font-medium text-gray-300 mb-4">{{ activeMedia.title || t('heritage.detail.document') }}</h3>
                        <a :href="resolveUrl(activeMedia.url)" target="_blank" class="px-6 py-2 bg-primary-600 hover:bg-primary-500 text-white rounded-lg transition-colors flex items-center">
                            {{ t('heritage.detail.viewOriginal') }}
                            <svg class="w-4 h-4 ml-2" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"></path></svg>
                        </a>
                      </div>
                  </div>
              </div>
              
              <!-- Empty State -->
              <div v-else class="w-full h-64 bg-neutral-800 rounded-xl flex items-center justify-center border border-neutral-700">
                  <span class="text-neutral-500 flex items-center">
                      <svg class="w-5 h-5 mr-2" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z"></path></svg>
                      {{ t('heritage.detail.noMedia') }}
                  </span>
              </div>
              
              <!-- Media Playlist/Gallery Selector -->
              <div v-if="allMedia.length > 1" class="mt-4 flex gap-3 overflow-x-auto py-2 px-1 custom-scrollbar">
                  <button 
                    v-for="(media, idx) in allMedia" 
                    :key="idx" 
                    type="button"
                    @click="selectMedia(media)"
                    :aria-label="t('heritage.detail.showMedia', { title: media.type === 'image' ? (media.alt || media.title || '') : (media.title || '') })"
                    :aria-pressed="activeMedia?.id === media.id"
                    data-testid="media-thumb"
                    class="relative shrink-0 w-24 h-16 rounded-lg overflow-hidden border-2 transition-all duration-200 group"
                    :class="activeMedia?.id === media.id ? 'border-primary-500 ring-2 ring-primary-500/50' : 'border-transparent opacity-60 hover:opacity-100 hover:border-gray-500'"
                  >
                      <!-- Thumbnail Logic -->
                      <img v-if="media.type === 'image'" :src="media.url" alt="" class="w-full h-full object-cover">
                      <div v-else class="w-full h-full bg-neutral-800 flex items-center justify-center">
                          <span v-if="media.type === 'video'" aria-hidden="true">🎥</span>
                          <span v-else-if="media.type === 'audio'" aria-hidden="true">🎵</span>
                          <span v-else-if="media.type === 'document'" aria-hidden="true">📄</span>
                      </div>
                      
                      <!-- Type Indicator Overlay -->
                      <div class="absolute inset-0 flex items-center justify-center bg-black/40 opacity-0 group-hover:opacity-100 transition-opacity" aria-hidden="true">
                         <span class="text-white text-xs font-bold capitalize">{{ media.type }}</span>
                      </div>
                  </button>
              </div>

          </div>
      </div>

      <!-- Main Content Grid (Original) -->
      <div class="max-w-7xl mx-auto px-4 md:px-6 mt-8 grid grid-cols-1 lg:grid-cols-3 gap-8">
        
        <!-- Left Column: Content -->
        <div class="space-y-8 lg:col-span-2">
          
          <!-- Description Card -->
          <div class="bg-white rounded-2xl shadow-xl p-8 overflow-hidden relative group">
             <!-- Decorative background element -->
             <div class="absolute -top-10 -right-10 w-40 h-40 bg-primary-100 rounded-full blur-3xl opacity-50 group-hover:opacity-75 transition-opacity duration-700"></div>

            <h2 class="font-display text-2xl font-bold text-gray-900 mb-6 flex items-center">
              <span class="bg-primary-100 text-primary-600 p-2 rounded-lg mr-3">
                <svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h7"></path></svg>
              </span>
              {{ t('heritage.detail.about') }}
            </h2>
            <!-- whitespace-pre-line keeps the contributor's paragraph breaks (plain text, never v-html). -->
            <div class="prose prose-lg text-gray-600 leading-relaxed max-w-none whitespace-pre-line">{{ item.description }}
            </div>
            <p v-if="item.ai_assisted" class="relative mt-4"><AiBadge /></p>
          </div>

          <!-- V3 Fase 2: the item explained per level (approved summaries; authors draft them) -->
          <ItemSummaries
            v-if="item.status === 'published'"
            :item-id="String(item.id)"
            :city-slug="item.city?.slug ?? null"
            :description="item.description"
          />

          <!-- Educational Characteristics (Glassy Grid) -->
          <div v-if="educationalEntries.length > 0 || (canEditLom && item.lom_metadata?.id)" class="bg-gradient-to-br from-white to-neutral-50 rounded-2xl shadow-xl p-8 border border-neutral-100">
             <div class="flex items-center justify-between mb-6">
               <h2 class="font-display text-2xl font-bold text-gray-900 flex items-center">
                <span class="bg-secondary-100 text-secondary-600 p-2 rounded-lg mr-3">
                  <svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253"></path></svg>
                </span>
                {{ t('heritage.detail.educationalContext') }}
              </h2>
              <button
                v-if="canEditLom && item.lom_metadata?.id && !lomEditing"
                type="button"
                @click="lomEditing = true"
                class="px-4 py-2 text-sm font-medium rounded-lg border border-secondary-300 text-secondary-700 hover:bg-secondary-50 transition"
              >
                {{ t('heritage.detail.editEducational') }}
              </button>
            </div>

            <!-- Inline LOM editor (curator/teacher) -->
            <LomEditor
              v-if="lomEditing && item.lom_metadata?.id"
              :lom-id="item.lom_metadata.id"
              :metadata="item.lom_metadata"
              :language="item.lom_metadata?.language"
              @saved="onLomSaved"
              @cancel="lomEditing = false"
            />

            <div v-else-if="educationalEntries.length === 0" class="text-sm text-gray-500">
              {{ t('heritage.detail.noEducationalYet') }}
            </div>

            <template v-else>
            <div class="grid grid-cols-1 md:grid-cols-2 gap-6" v-for="(edu, idx) in educationalEntries" :key="idx">
               <!-- Card Item -->
              <div class="bg-white p-4 rounded-xl shadow-sm border border-gray-100 hover:shadow-md transition-shadow">
                <span class="text-xs font-bold text-secondary-600 uppercase tracking-wider mb-1 block">{{ t('heritage.detail.resourceType') }}</span>
                <span class="text-gray-900 font-medium capitalize">{{ translateLom('resource_type', edu.learning_resource_type, 'heritage.detail.na') }}</span>
              </div>
               <!-- Card Item -->
              <div class="bg-white p-4 rounded-xl shadow-sm border border-gray-100 hover:shadow-md transition-shadow">
                <span class="text-xs font-bold text-secondary-600 uppercase tracking-wider mb-1 block">{{ t('heritage.detail.difficulty') }}</span>
                <span class="text-gray-900 font-medium capitalize">{{ translateLom('difficulty', edu.difficulty, 'heritage.detail.unspecified') }}</span>
              </div>
               <!-- Card Item -->
              <div class="bg-white p-4 rounded-xl shadow-sm border border-gray-100 hover:shadow-md transition-shadow">
                <span class="text-xs font-bold text-secondary-600 uppercase tracking-wider mb-1 block">{{ t('heritage.detail.targetAudience') }}</span>
                <span class="text-gray-900 font-medium capitalize">{{ translateLom('audience', edu.intended_end_user_role, 'heritage.detail.general') }}</span>
              </div>
               <!-- Card Item -->
              <div class="bg-white p-4 rounded-xl shadow-sm border border-gray-100 hover:shadow-md transition-shadow">
                <span class="text-xs font-bold text-secondary-600 uppercase tracking-wider mb-1 block">{{ t('heritage.detail.learningTime') }}</span>
                <span class="text-gray-900 font-medium">{{ edu.typical_learning_time || t('heritage.detail.selfPaced') }}</span>
              </div>
            </div>
            </template>

            <!-- The item's shared question bank (curators/teachers): what lesson
                 plans pull in with «Importar preguntas de la ficha». Mounted on
                 demand so viewers don't pay for the extra GET. -->
            <section
              v-if="canEditLom && item.lom_metadata?.id && !lomEditing"
              class="mt-6 pt-6 border-t border-neutral-200"
              data-test="question-bank"
            >
              <div class="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 class="text-lg font-semibold text-gray-900">{{ t('heritage.detail.questionBank.title') }}</h3>
                  <p class="text-sm text-gray-600">{{ t('heritage.detail.questionBank.help') }}</p>
                </div>
                <button
                  type="button"
                  class="min-h-11 px-4 py-2 text-sm font-medium rounded-lg border border-secondary-300 text-secondary-700 hover:bg-secondary-50 transition"
                  :aria-expanded="quizBankOpen ? 'true' : 'false'"
                  aria-controls="question-bank-editor"
                  data-test="question-bank-toggle"
                  @click="quizBankOpen = !quizBankOpen"
                >
                  {{ quizBankOpen ? t('heritage.detail.questionBank.hide') : t('heritage.detail.questionBank.edit') }}
                </button>
              </div>
              <QuizEditor v-if="quizBankOpen" id="question-bank-editor" class="mt-4" :lom-general-id="String(item.lom_metadata.id)" />
            </section>
          </div>

          <!-- Rights & Info -->
          <div v-if="rightsMetadata" class="grid grid-cols-1 md:grid-cols-2 gap-6">
            <div class="bg-white rounded-2xl p-6 shadow-lg border-l-4 border-primary-500">
               <h3 class="text-lg font-bold text-gray-900 mb-2">{{ t('heritage.detail.rightsUsage') }}</h3>
               <LicenseBadge class="mb-1" :license="rightsMetadata.license" :attribution="rightsMetadata.attribution" />
               <p class="text-gray-600 text-sm">
                 {{ t('heritage.detail.cost') }}: <span class="font-medium text-gray-900">{{ rightsMetadata.cost ? t('heritage.detail.paid') : t('heritage.detail.free') }}</span>
               </p>
            </div>
             <div class="bg-white rounded-2xl p-6 shadow-lg border-l-4 border-secondary-500">
               <h3 class="text-lg font-bold text-gray-900 mb-2">{{ t('heritage.detail.metadata') }}</h3>
                <p class="text-gray-600 text-sm mb-1">
                 {{ t('heritage.detail.language') }}: <span class="font-medium text-gray-900 uppercase">{{ item.lom_metadata?.language || 'es' }}</span>
               </p>
               <p class="text-gray-600 text-sm truncate">
                 {{ t('heritage.detail.coverage') }}: <span class="font-medium text-gray-900">{{ item.lom_metadata?.coverage || t('heritage.detail.global') }}</span>
               </p>
            </div>
          </div>

          <!-- Comments/Annotations Area -->
          <div class="bg-white rounded-2xl shadow-xl p-8">
            <h2 class="font-display text-2xl font-bold text-gray-900 mb-6">{{ t('heritage.detail.communityInsights') }}</h2>
            <AnnotationList v-if="item.id" :heritage-item-id="item.id" />
          </div>

        </div>

        <!-- Right Column: Map & Actions -->
        <div class="lg:col-span-1 space-y-6">
          
          <!-- Map Card -->
          <div v-if="item.location" class="bg-white p-2 rounded-2xl shadow-xl">
             <div class="h-64 md:h-80 w-full rounded-xl overflow-hidden">
                 <LocationPickerMap :latlng="center" :zoom="zoom" readonly />
             </div>
             <div class="p-4">
               <h3 class="font-bold text-gray-900">{{ t('heritage.detail.exploreLocation') }}</h3>
               <p class="text-sm text-gray-500 mt-1 flex items-start">
                  <svg class="w-4 h-4 mr-1 text-primary-500 mt-0.5 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17.657 16.657L13.414 20.9a1.998 1.998 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0z"></path></svg>
                  {{ item.address }}
               </p>
               <a
                 v-if="directionsUrl"
                 :href="directionsUrl"
                 target="_blank"
                 rel="noopener noreferrer"
                 class="block text-center w-full mt-4 bg-gray-900 text-white py-2 rounded-lg text-sm font-medium hover:bg-gray-800 transition-colors"
               >
                 {{ t('heritage.detail.getDirections') }}
               </a>
             </div>
          </div>

          <!-- Quick Stats / Sticky Sidebar placeholder -->
          <div class="bg-secondary-50 border border-secondary-100 rounded-2xl p-6 shadow-sm">
            <h3 class="font-display text-lg font-bold text-secondary-900 mb-4">{{ t('heritage.detail.quickFacts') }}</h3>
            <ul class="space-y-4">
              <li class="flex items-center justify-between text-sm">
                 <span class="text-secondary-600">{{ t('heritage.detail.created') }}</span>
                 <span class="text-secondary-800 font-medium">{{ createdAtLabel }}</span>
              </li>
              <!-- SCORM export needs a session (JWT); anonymous visitors get a sign-in hint. -->
              <li class="pt-4 border-t border-secondary-200">
                <button
                  v-if="authStore.isAuthenticated"
                  class="w-full bg-primary-600 text-white py-2.5 rounded-lg font-medium hover:bg-primary-700 transition-colors disabled:opacity-60"
                  :disabled="scormDownloading"
                  @click="downloadScorm"
                >
                  {{ scormDownloading ? t('heritage.detail.downloadingScorm') : t('heritage.detail.downloadScorm') }}
                </button>
                <router-link
                  v-else
                  :to="{ path: '/login', query: { redirect: route.fullPath } }"
                  class="flex items-center justify-center min-h-11 text-center text-sm text-secondary-700 underline"
                >
                  {{ t('learn.labels.loginToDownload') }}
                </router-link>
                <div v-if="scormError" class="text-sm text-red-600 mt-2">{{ scormError }}</div>
              </li>
            </ul>
          </div>

          <!-- Relations (LOM) — public only when there is something to show -->
          <div v-if="canEditLom || existingLomRelations.length" class="bg-white rounded-2xl p-6 shadow-xl border border-neutral-100">
            <h3 class="font-display text-lg font-bold text-gray-900 mb-4">{{ t('heritage.detail.relationsTitle') }}</h3>

            <div v-if="existingLomRelations.length === 0" class="text-sm text-gray-500">
              {{ t('heritage.detail.relationsNone') }}
            </div>

            <ul v-else class="space-y-3">
              <li v-for="rel in existingLomRelations" :key="rel.id" class="text-sm text-gray-700">
                <span class="font-medium text-gray-900">{{ te(`heritage.detail.relationKinds.${rel.kind}`) ? t(`heritage.detail.relationKinds.${rel.kind}`) : rel.kind }}</span>
                <span class="text-gray-500">→</span>
                <router-link
                  v-if="rel.target_heritage_item"
                  :to="cityPath(`/heritage/${rel.target_heritage_item}`)"
                  class="text-primary-600 hover:text-primary-800 font-medium"
                >
                  {{ rel.target_heritage_item }}
                </router-link>
                <span v-else-if="rel.target_media_file" class="font-medium">
                  {{ resolveMediaLabel(rel.target_media_file) }}
                </span>
                <a v-else-if="rel.target_url" :href="rel.target_url" target="_blank" rel="noopener" class="text-primary-600 hover:text-primary-800 font-medium">
                  {{ rel.target_url }}
                </a>
                <span v-else class="text-gray-500">—</span>
                <div v-if="rel.description" class="text-xs text-gray-500 mt-1">{{ rel.description }}</div>
              </li>
            </ul>

            <!-- Authoring form (raw ids) — education authors only, like the LOM editor. -->
            <div v-if="canEditLom" class="mt-6 pt-6 border-t border-neutral-200">
              <h4 class="font-semibold text-gray-900 mb-3">{{ t('heritage.detail.relationsAdd') }}</h4>

              <div class="flex items-center gap-4 text-sm mb-4">
                <label class="inline-flex items-center gap-2">
                  <input type="radio" class="text-primary-600" value="media" v-model="relationTargetType" />
                  {{ t('heritage.detail.relationsTargetMedia') }}
                </label>
                <label class="inline-flex items-center gap-2">
                  <input type="radio" class="text-primary-600" value="item" v-model="relationTargetType" />
                  {{ t('heritage.detail.relationsTargetItem') }}
                </label>
                <label class="inline-flex items-center gap-2">
                  <input type="radio" class="text-primary-600" value="url" v-model="relationTargetType" />
                  {{ t('heritage.detail.relationsTargetUrl') }}
                </label>
              </div>

              <div class="space-y-3">
                <div>
                  <label class="block text-xs font-bold text-gray-600 uppercase tracking-wider mb-1">{{ t('heritage.detail.relationsKind') }}</label>
                  <select v-model="relationKind" class="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm">
                    <option v-for="opt in relationKindOptions" :key="opt.value" :value="opt.value">
                      {{ te(opt.labelKey) ? t(opt.labelKey) : opt.value }}
                    </option>
                  </select>
                </div>

                <div v-if="relationTargetType === 'media'">
                  <label class="block text-xs font-bold text-gray-600 uppercase tracking-wider mb-1">{{ t('heritage.detail.relationsTarget') }}</label>
                  <select v-model="relationTargetMediaId" class="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm" :disabled="selectableTargetMedia.length === 0">
                    <option value="">{{ t('heritage.detail.relationsChoose') }}</option>
                    <option v-for="m in selectableTargetMedia" :key="m.id" :value="m.id">{{ m.title || m.id }}</option>
                  </select>
                  <div v-if="selectableTargetMedia.length === 0" class="text-xs text-gray-500 mt-1">
                    {{ t('heritage.detail.relationsNeedMoreMedia') }}
                  </div>
                </div>

                <div v-else-if="relationTargetType === 'item'">
                  <label class="block text-xs font-bold text-gray-600 uppercase tracking-wider mb-1">{{ t('heritage.detail.relationsTarget') }}</label>
                  <input v-model="relationTargetHeritageItemId" type="text" class="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm" :placeholder="t('heritage.detail.relationsItemIdPlaceholder')" />
                </div>

                <div v-else>
                  <label class="block text-xs font-bold text-gray-600 uppercase tracking-wider mb-1">{{ t('heritage.detail.relationsTarget') }}</label>
                  <input v-model="relationTargetUrl" type="url" class="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm" placeholder="https://" />
                </div>

                <div>
                  <label class="block text-xs font-bold text-gray-600 uppercase tracking-wider mb-1">{{ t('heritage.detail.relationsDescription') }}</label>
                  <textarea v-model="relationDescription" rows="2" class="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm"></textarea>
                </div>

                <div v-if="relationError" class="text-sm text-red-600">
                  {{ relationError }}
                </div>

                <button
                  class="w-full bg-primary-600 text-white py-2.5 rounded-lg font-medium hover:bg-primary-700 transition-colors disabled:opacity-60"
                  :disabled="relationSaving"
                  @click="createLomRelation"
                >
                  {{ relationSaving ? t('heritage.detail.relationsSaving') : t('heritage.detail.relationsSave') }}
                </button>
              </div>
            </div>
          </div>
        </div>

      </div>
    </div>
    
    <!-- Not Found State -->
    <div v-else class="text-center py-20">
      <h2 class="text-2xl font-display font-bold text-gray-900">{{ t('heritage.detail.notFound') }}</h2>
      <p class="text-gray-500 mt-2">{{ t('heritage.detail.notFoundDesc') }}</p>
       <router-link :to="cityPath('/explore')" class="inline-block mt-6 text-primary-600 hover:text-primary-800 font-medium">
        &larr; {{ t('heritage.detail.backToExplore') }}
      </router-link>
    </div>
  </div>
</template>

<style scoped>
/* Leaflet map z-index fix */
.leaflet-container {
    z-index: 1;
}

.custom-scrollbar::-webkit-scrollbar {
  height: 6px;
}
.custom-scrollbar::-webkit-scrollbar-track {
  background: #1a1a1a;
  border-radius: 4px;
}
.custom-scrollbar::-webkit-scrollbar-thumb {
  background: #444;
  border-radius: 4px;
}
.custom-scrollbar::-webkit-scrollbar-thumb:hover {
  background: #666;
}
</style>
