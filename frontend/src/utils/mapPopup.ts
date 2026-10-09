/** Fields of a map marker the popup renders. */
export interface PopupMarker {
  title: string
  category?: string
  image?: string
  /** Alternative text of the image (alt_text → caption → "Imagen de {title}"). */
  imageAlt?: string
}

/**
 * Build a heritage-marker popup as a DOM node. Titles, categories and image
 * URLs are user-contributed, so they go through textContent / attributes —
 * never string-interpolated HTML (that was a stored-XSS vector in Leaflet's
 * bindPopup). The details button is wired directly to `onDetails`.
 */
export function buildMarkerPopup(
  marker: PopupMarker,
  detailsLabel: string,
  onDetails: () => void,
): HTMLElement {
  const root = document.createElement('div')
  root.style.minWidth = '200px'

  if (marker.image) {
    const img = document.createElement('img')
    img.src = marker.image
    img.alt = marker.imageAlt?.trim() || marker.title
    Object.assign(img.style, {
      width: '100%',
      height: '120px',
      objectFit: 'cover',
      borderRadius: '4px',
      marginBottom: '8px',
    })
    root.appendChild(img)
  }

  const title = document.createElement('h3')
  title.textContent = marker.title
  Object.assign(title.style, { fontWeight: '600', fontSize: '16px', marginBottom: '4px' })
  root.appendChild(title)

  if (marker.category) {
    const category = document.createElement('p')
    category.textContent = marker.category
    Object.assign(category.style, { color: '#6b7280', fontSize: '14px', marginBottom: '4px' })
    root.appendChild(category)
  }

  const button = document.createElement('button')
  button.type = 'button'
  button.textContent = detailsLabel
  Object.assign(button.style, {
    marginTop: '8px',
    padding: '6px 12px',
    backgroundColor: '#c76b4a',
    color: 'white',
    border: 'none',
    borderRadius: '4px',
    cursor: 'pointer',
    fontSize: '14px',
    width: '100%',
  })
  button.addEventListener('click', onDetails)
  root.appendChild(button)

  return root
}
