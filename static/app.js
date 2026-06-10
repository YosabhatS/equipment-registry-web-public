const { createApp, ref, reactive, computed, onMounted, onUnmounted, watch } = Vue

// ── API helper ──────────────────────────────────────────────────────────────
async function handleUnauthorized() {
  try { await fetch('/api/auth/logout', { method: 'POST', credentials: 'include' }) } catch {}
  currentUser.value = null
  goTo('login')
}

async function api(method, path, body = null) {
  const opts = { method, headers: {}, credentials: 'include' }
  if (body) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body) }
  const res = await fetch('/api' + path, opts)
  if (res.status === 401) { await handleUnauthorized(); return }
  const data = res.headers.get('content-type')?.includes('json') ? await res.json() : {}
  if (!res.ok) throw new Error(data.detail || `Error ${res.status}`)
  return data
}

// ── Toast ────────────────────────────────────────────────────────────────────
const toasts = ref([])
function showToast(msg, type = 'success') {
  const id = Date.now()
  toasts.value.push({ id, msg, type })
  setTimeout(() => { toasts.value = toasts.value.filter(t => t.id !== id) }, 3500)
}

// ── App state ────────────────────────────────────────────────────────────────
const currentUser = ref(null)
const page = ref('login')   // login | force_pw | search | add | import | export | settings | admin

function goTo(p) {
  // Defence-in-depth: backend already enforces require_admin on these routes,
  // but blocking the page switch avoids rendering admin UI that would error out.
  if ((p === 'admin' || p === 'import' || p === 'audit') && currentUser.value?.role !== 'admin') {
    showToast && showToast('เฉพาะผู้ดูแลระบบเท่านั้น', 'error')
    return
  }
  page.value = p
}

// ── Lookups (shared) ─────────────────────────────────────────────────────────
const lookups = reactive({ acquisition_methods: [], fund_types: [], statuses: [], locations: [], fiscal_years: [] })
async function loadLookups() {
  const data = await api('GET', '/lookups')
  Object.assign(lookups, data)
}

// ════════════════════════════════════════════════════════════════════════════
// LoginPage
// ════════════════════════════════════════════════════════════════════════════
const LoginPage = {
  setup() {
    const form = reactive({ username: '', password: '' })
    const error = ref('')
    async function submit() {
      error.value = ''
      try {
        const user = await api('POST', '/auth/login', form)
        currentUser.value = user
        if (user.force_change_pw) {
          // Skip loadLookups — the user is locked out of every endpoint
          // except /auth/change-password until they rotate the password.
          goTo('force_pw')
        } else {
          await loadLookups()
          goTo('search')
        }
      } catch (e) { error.value = e.message }
    }
    return { form, error, submit }
  },
  template: `
  <div class="min-h-screen flex items-center justify-center">
    <div class="bg-white rounded-xl shadow-lg p-8 w-full max-w-sm">
      <h1 class="text-2xl font-bold text-center mb-1">ระบบทะเบียนครุภัณฑ์</h1>
      <p class="text-center text-gray-500 text-sm mb-6">งานสารสนเทศ</p>
      <div v-if="error" class="bg-red-50 border border-red-300 text-red-700 rounded p-2 mb-4 text-sm">{{ error }}</div>
      <label class="block text-sm font-medium mb-1">ชื่อผู้ใช้</label>
      <input v-model="form.username" @keyup.enter="submit" class="w-full border rounded px-3 py-2 mb-3 focus:outline-none focus:ring-2 focus:ring-blue-400" />
      <label class="block text-sm font-medium mb-1">รหัสผ่าน</label>
      <input type="password" v-model="form.password" @keyup.enter="submit" class="w-full border rounded px-3 py-2 mb-5 focus:outline-none focus:ring-2 focus:ring-blue-400" />
      <button @click="submit" class="w-full bg-blue-600 hover:bg-blue-700 text-white font-semibold rounded py-2">เข้าสู่ระบบ</button>
    </div>
  </div>`
}

// ════════════════════════════════════════════════════════════════════════════
// ForceChangePwPage
// ════════════════════════════════════════════════════════════════════════════
const ForceChangePwPage = {
  setup() {
    const form = reactive({ current_password: '', new_password: '', confirm_password: '' })
    const error = ref('')
    async function submit() {
      error.value = ''
      try {
        await api('POST', '/auth/change-password', form)
        showToast('เปลี่ยนรหัสผ่านสำเร็จ')
        currentUser.value.force_change_pw = false
        // Lookups were intentionally skipped during the initial login because
        // get_current_user blocked force_change_pw users. Fetch them now that
        // the user is no longer locked out.
        await loadLookups()
        goTo('search')
      } catch (e) { error.value = e.message }
    }
    return { form, error, submit }
  },
  template: `
  <div class="min-h-screen flex items-center justify-center">
    <div class="bg-white rounded-xl shadow-lg p-8 w-full max-w-sm">
      <h2 class="text-xl font-bold mb-2">กรุณาเปลี่ยนรหัสผ่าน</h2>
      <p class="text-gray-500 text-sm mb-4">รหัสผ่านเริ่มต้นต้องถูกเปลี่ยนก่อนใช้งาน</p>
      <div v-if="error" class="bg-red-50 border border-red-300 text-red-700 rounded p-2 mb-3 text-sm">{{ error }}</div>
      <label class="block text-sm font-medium mb-1">รหัสผ่านปัจจุบัน</label>
      <input type="password" v-model="form.current_password" class="w-full border rounded px-3 py-2 mb-3" />
      <label class="block text-sm font-medium mb-1">รหัสผ่านใหม่</label>
      <input type="password" v-model="form.new_password" class="w-full border rounded px-3 py-2 mb-3" />
      <label class="block text-sm font-medium mb-1">ยืนยันรหัสผ่านใหม่</label>
      <input type="password" v-model="form.confirm_password" @keyup.enter="submit" class="w-full border rounded px-3 py-2 mb-5" />
      <button @click="submit" class="w-full bg-blue-600 hover:bg-blue-700 text-white font-semibold rounded py-2">เปลี่ยนรหัสผ่าน</button>
    </div>
  </div>`
}

// ════════════════════════════════════════════════════════════════════════════
// EquipmentForm (shared component for Add + Detail)
// ════════════════════════════════════════════════════════════════════════════
const EquipmentForm = {
  props: ['modelValue'],
  emits: ['update:modelValue'],
  setup(props, { emit }) {
    function update(key, val) { emit('update:modelValue', { ...props.modelValue, [key]: val }) }
    return { update, lookups }
  },
  template: `
  <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
    <div class="md:col-span-2">
      <label class="block text-sm font-medium mb-1">เลขทะเบียน <span class="text-red-500">*</span></label>
      <input :value="modelValue.registration_no" @input="update('registration_no', $event.target.value)" class="w-full border rounded px-3 py-2" />
    </div>
    <div class="md:col-span-2">
      <label class="block text-sm font-medium mb-1">ชื่อครุภัณฑ์ <span class="text-red-500">*</span></label>
      <input :value="modelValue.name" @input="update('name', $event.target.value)" class="w-full border rounded px-3 py-2" />
    </div>
    <div class="md:col-span-2">
      <label class="block text-sm font-medium mb-1">รายละเอียด</label>
      <textarea :value="modelValue.description" @input="update('description', $event.target.value)" rows="2" class="w-full border rounded px-3 py-2"></textarea>
    </div>
    <div>
      <label class="block text-sm font-medium mb-1">ยี่ห้อ</label>
      <input :value="modelValue.brand" @input="update('brand', $event.target.value)" class="w-full border rounded px-3 py-2" />
    </div>
    <div>
      <label class="block text-sm font-medium mb-1">รุ่น</label>
      <input :value="modelValue.model" @input="update('model', $event.target.value)" class="w-full border rounded px-3 py-2" />
    </div>
    <div>
      <label class="block text-sm font-medium mb-1">ประเทศที่ผลิต</label>
      <input :value="modelValue.country_of_origin" @input="update('country_of_origin', $event.target.value)" class="w-full border rounded px-3 py-2" />
    </div>
    <div>
      <label class="block text-sm font-medium mb-1">ปีงบประมาณ</label>
      <input type="number" :value="modelValue.fiscal_year || ''" @input="update('fiscal_year', $event.target.value ? parseInt($event.target.value) : null)" placeholder="ไม่ระบุ" class="w-full border rounded px-3 py-2" />
    </div>
    <div>
      <label class="block text-sm font-medium mb-1">จำนวน</label>
      <input type="number" min="1" :value="modelValue.quantity ?? 1" @input="update('quantity', parseInt($event.target.value) || 1)" class="w-full border rounded px-3 py-2" />
    </div>
    <div>
      <label class="block text-sm font-medium mb-1">หน่วยนับ</label>
      <input :value="modelValue.unit" @input="update('unit', $event.target.value)" class="w-full border rounded px-3 py-2" />
    </div>
    <div>
      <label class="block text-sm font-medium mb-1">ราคาต่อหน่วย</label>
      <input type="number" step="0.01" min="0" :value="modelValue.unit_price ?? ''" @input="update('unit_price', $event.target.value ? parseFloat($event.target.value) : null)" class="w-full border rounded px-3 py-2" />
    </div>
    <div>
      <label class="block text-sm font-medium mb-1">วิธีได้มา</label>
      <select :value="modelValue.acquisition_method_id" @change="update('acquisition_method_id', $event.target.value ? parseInt($event.target.value) : null)" class="w-full border rounded px-3 py-2">
        <option value="">— ไม่ระบุ —</option>
        <option v-for="a in lookups.acquisition_methods" :key="a.id" :value="a.id">{{ a.name }}</option>
      </select>
    </div>
    <div>
      <label class="block text-sm font-medium mb-1">ประเภทเงิน</label>
      <select :value="modelValue.fund_type_id" @change="update('fund_type_id', $event.target.value ? parseInt($event.target.value) : null)" class="w-full border rounded px-3 py-2">
        <option value="">— ไม่ระบุ —</option>
        <option v-for="f in lookups.fund_types" :key="f.id" :value="f.id">{{ f.name }}</option>
      </select>
    </div>
    <div>
      <label class="block text-sm font-medium mb-1">สถานะ</label>
      <select :value="modelValue.status_id" @change="update('status_id', $event.target.value ? parseInt($event.target.value) : null)" class="w-full border rounded px-3 py-2">
        <option value="">— ไม่ระบุ —</option>
        <option v-for="s in lookups.statuses" :key="s.id" :value="s.id">{{ s.name }}</option>
      </select>
    </div>
    <div class="md:col-span-2">
      <label class="block text-sm font-medium mb-1">อาคาร / หน่วยงาน</label>
      <input :value="modelValue.building" @input="update('building', $event.target.value)" class="w-full border rounded px-3 py-2" />
    </div>
  </div>`
}

// ── Shared helper ────────────────────────────────────────────────────────────
function statusClass(name) {
  if (!name) return ''
  if (name.includes('ชำรุด')) return 'status-broken'
  if (name.includes('จำหน่าย')) return 'status-disposed'
  return ''
}

// ════════════════════════════════════════════════════════════════════════════
// DetailModal
// ════════════════════════════════════════════════════════════════════════════
const DetailModal = {
  props: ['eqId'],
  emits: ['close', 'saved', 'deleted'],
  components: { EquipmentForm },
  setup(props, { emit }) {
    const form = ref({})
    const history = ref([])
    const loading = ref(true)

    async function load() {
      loading.value = true
      try {
        const data = await api('GET', `/equipment/${props.eqId}`)
        if (!data) return
        form.value = data
        const hist = await api('GET', `/equipment/${props.eqId}/history`)
        history.value = hist || []
      } catch (e) {
        showToast(e.message, 'error')
      } finally {
        loading.value = false
      }
    }

    onMounted(load)

    async function save() {
      if (!confirm('ยืนยันการบันทึกการแก้ไขข้อมูลครุภัณฑ์นี้?')) return
      try {
        await api('PUT', `/equipment/${props.eqId}`, form.value)
        showToast('บันทึกสำเร็จ')
        await loadLookups()
        emit('saved')
      } catch (e) { showToast(e.message, 'error') }
    }

    async function remove() {
      if (!confirm('ยืนยันการลบครุภัณฑ์นี้?')) return
      try {
        await api('DELETE', `/equipment/${props.eqId}`)
        showToast('ลบสำเร็จ', 'warn')
        emit('deleted')
      } catch (e) { showToast(e.message, 'error') }
    }

    return { form, history, loading, save, remove, statusClass }
  },
  template: `
  <div class="modal-backdrop" @click.self="$emit('close')">
    <div class="modal-box">
      <div class="flex justify-between items-center mb-4">
        <h2 class="text-xl font-bold">รายละเอียดครุภัณฑ์</h2>
        <button @click="$emit('close')" class="text-gray-400 hover:text-gray-700 text-2xl leading-none">&times;</button>
      </div>
      <div v-if="loading" class="text-center py-8 text-gray-400">กำลังโหลด...</div>
      <template v-else>
        <equipment-form v-model="form" />
        <div v-if="history.length" class="mt-5">
          <h3 class="font-semibold mb-2 text-gray-700">ประวัติสถานที่</h3>
          <table class="w-full text-sm border-collapse">
            <thead><tr class="bg-gray-100"><th class="text-left px-2 py-1">วันที่</th><th class="text-left px-2 py-1">สถานที่</th><th class="text-left px-2 py-1">หมายเหตุ</th></tr></thead>
            <tbody>
              <tr v-for="h in history" :key="h.id" class="border-b">
                <td class="px-2 py-1">{{ h.moved_at }}</td>
                <td class="px-2 py-1">{{ h.building }}</td>
                <td class="px-2 py-1">{{ h.note }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="flex justify-between mt-5">
          <button @click="remove" class="bg-red-500 hover:bg-red-600 text-white px-4 py-2 rounded">ลบ</button>
          <div class="flex gap-2">
            <button @click="$emit('close')" class="border px-4 py-2 rounded hover:bg-gray-50">ยกเลิก</button>
            <button @click="save" class="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded">บันทึก</button>
          </div>
        </div>
      </template>
    </div>
  </div>`
}

// ════════════════════════════════════════════════════════════════════════════
// SearchPage
// ════════════════════════════════════════════════════════════════════════════
const SearchPage = {
  components: { DetailModal },
  setup() {
    const rows = ref([])
    const total = ref(0)
    const totalPages = ref(1)
    const currentPage = ref(0)
    const searchText = ref('')
    const orderBy = ref(null)
    const orderDir = ref('ASC')
    const selectedEqId = ref(null)
    const showFilters = ref(false)
    const filters = reactive({ fiscal_year: null, status_id: null, acquisition_method_id: null, fund_type_id: null })
    let debounceTimer = null

    async function load() {
      const params = new URLSearchParams({ page: currentPage.value, order_dir: orderDir.value })
      if (searchText.value) params.append('q', searchText.value)
      if (orderBy.value) params.append('order_by', orderBy.value)
      if (filters.fiscal_year) params.append('fiscal_year', filters.fiscal_year)
      if (filters.status_id) params.append('status_id', filters.status_id)
      if (filters.acquisition_method_id) params.append('acquisition_method_id', filters.acquisition_method_id)
      if (filters.fund_type_id) params.append('fund_type_id', filters.fund_type_id)
      const data = await api('GET', `/equipment?${params}`)
      if (!data) return
      rows.value = data.rows
      total.value = data.total
      totalPages.value = data.total_pages
      currentPage.value = data.page
    }

    function onSearch() {
      clearTimeout(debounceTimer)
      debounceTimer = setTimeout(() => { currentPage.value = 0; load() }, 300)
    }

    function sortBy(col) {
      if (orderBy.value === col) orderDir.value = orderDir.value === 'ASC' ? 'DESC' : 'ASC'
      else { orderBy.value = col; orderDir.value = 'ASC' }
      currentPage.value = 0
      load()
    }

    function clearFilters() { Object.assign(filters, { fiscal_year: null, status_id: null, acquisition_method_id: null, fund_type_id: null }); currentPage.value = 0; load() }

    function formatPrice(v) { return v != null ? Number(v).toLocaleString('th-TH', { minimumFractionDigits: 2 }) : '' }

    async function quickExport() {
      const params = new URLSearchParams()
      if (searchText.value) params.append('q', searchText.value)
      if (filters.fiscal_year) params.append('fiscal_year', filters.fiscal_year)
      if (filters.status_id) params.append('status_id', filters.status_id)
      if (filters.acquisition_method_id) params.append('acquisition_method_id', filters.acquisition_method_id)
      if (filters.fund_type_id) params.append('fund_type_id', filters.fund_type_id)
      try {
        const res = await fetch(`/api/export?${params}`, { credentials: 'include' })
        if (res.status === 401) { await handleUnauthorized(); return }
        if (!res.ok) { showToast('ส่งออกล้มเหลว', 'error'); return }
        const blob = await res.blob()
        const disp = res.headers.get('Content-Disposition') || ''
        const m = disp.match(/filename\*=UTF-8''(.+)/)
        const filename = m ? decodeURIComponent(m[1]) : 'export.xlsx'
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url; a.download = filename; a.click()
        URL.revokeObjectURL(url)
        showToast('ส่งออกสำเร็จ')
      } catch(e) { showToast(e.message, 'error') }
    }

    onMounted(load)

    return { rows, total, totalPages, currentPage, searchText, orderBy, orderDir,
             filters, showFilters, selectedEqId, lookups,
             load, onSearch, sortBy, clearFilters, statusClass, formatPrice, quickExport, goTo }
  },
  template: `
  <div>
    <!-- Search bar -->
    <div class="flex gap-2 mb-3">
      <input v-model="searchText" @input="onSearch" placeholder="ค้นหาเลขทะเบียน ชื่อ ยี่ห้อ..." class="flex-1 border rounded px-3 py-2" />
      <button @click="showFilters = !showFilters" class="border rounded px-3 py-2 hover:bg-gray-100 text-sm">{{ showFilters ? '▲' : '▼' }} ตัวกรอง</button>
      <button @click="goTo('import')" class="rounded px-3 py-2 text-sm whitespace-nowrap text-white bg-[#217a3c] hover:bg-[#28a745]">นำเข้า Excel</button>
      <button @click="quickExport" class="rounded px-3 py-2 text-sm whitespace-nowrap text-white bg-[#b7670a] hover:bg-[#e67e22]">ส่งออก xlsx</button>
    </div>

    <!-- Filters -->
    <div v-if="showFilters" class="bg-white border rounded p-3 mb-3 grid grid-cols-2 md:grid-cols-4 gap-2">
      <select v-model="filters.fiscal_year" @change="currentPage=0;load()" class="border rounded px-2 py-1 text-sm">
        <option :value="null">ทุกปีงบประมาณ</option>
        <option v-for="y in lookups.fiscal_years" :key="y" :value="y">{{ y }}</option>
      </select>
      <select v-model="filters.status_id" @change="currentPage=0;load()" class="border rounded px-2 py-1 text-sm">
        <option :value="null">ทุกสถานะ</option>
        <option v-for="s in lookups.statuses" :key="s.id" :value="s.id">{{ s.name }}</option>
      </select>
      <select v-model="filters.acquisition_method_id" @change="currentPage=0;load()" class="border rounded px-2 py-1 text-sm">
        <option :value="null">ทุกวิธีได้มา</option>
        <option v-for="a in lookups.acquisition_methods" :key="a.id" :value="a.id">{{ a.name }}</option>
      </select>
      <select v-model="filters.fund_type_id" @change="currentPage=0;load()" class="border rounded px-2 py-1 text-sm">
        <option :value="null">ทุกประเภทเงิน</option>
        <option v-for="f in lookups.fund_types" :key="f.id" :value="f.id">{{ f.name }}</option>
      </select>
      <button @click="clearFilters" class="col-span-2 md:col-span-4 text-sm text-blue-600 hover:underline text-left">ล้าง filter</button>
    </div>

    <!-- Result count -->
    <div class="text-sm text-gray-500 mb-2">ทั้งหมด {{ total }} รายการ</div>

    <!-- Table -->
    <div class="overflow-x-auto bg-white rounded border">
      <table class="w-full text-sm eq-table">
        <thead class="bg-gray-100 text-left">
          <tr>
            <th @click="sortBy('registration_no')" class="px-3 py-2 cursor-pointer select-none whitespace-nowrap">เลขทะเบียน <span v-if="orderBy==='registration_no'">{{ orderDir==='ASC'?'↑':'↓' }}</span></th>
            <th @click="sortBy('name')" class="px-3 py-2 cursor-pointer select-none">ชื่อครุภัณฑ์ <span v-if="orderBy==='name'">{{ orderDir==='ASC'?'↑':'↓' }}</span></th>
            <th @click="sortBy('brand')" class="px-3 py-2 cursor-pointer select-none">ยี่ห้อ <span v-if="orderBy==='brand'">{{ orderDir==='ASC'?'↑':'↓' }}</span></th>
            <th @click="sortBy('building')" class="px-3 py-2 cursor-pointer select-none">สถานที่ <span v-if="orderBy==='building'">{{ orderDir==='ASC'?'↑':'↓' }}</span></th>
            <th @click="sortBy('quantity')" class="px-3 py-2 cursor-pointer select-none text-right">จำนวน <span v-if="orderBy==='quantity'">{{ orderDir==='ASC'?'↑':'↓' }}</span></th>
            <th @click="sortBy('unit_price')" class="px-3 py-2 cursor-pointer select-none text-right">ราคา/หน่วย <span v-if="orderBy==='unit_price'">{{ orderDir==='ASC'?'↑':'↓' }}</span></th>
            <th @click="sortBy('fiscal_year')" class="px-3 py-2 cursor-pointer select-none text-right">ปี <span v-if="orderBy==='fiscal_year'">{{ orderDir==='ASC'?'↑':'↓' }}</span></th>
            <th @click="sortBy('status_name')" class="px-3 py-2 cursor-pointer select-none">สถานะ <span v-if="orderBy==='status_name'">{{ orderDir==='ASC'?'↑':'↓' }}</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!rows.length"><td colspan="8" class="text-center py-8 text-gray-400">ไม่พบข้อมูล</td></tr>
          <tr v-for="r in rows" :key="r.id" @click="selectedEqId = r.id" class="border-t">
            <td class="px-3 py-2 whitespace-nowrap">{{ r.registration_no }}</td>
            <td class="px-3 py-2">{{ r.name }}</td>
            <td class="px-3 py-2">{{ r.brand }}</td>
            <td class="px-3 py-2">{{ r.building }}</td>
            <td class="px-3 py-2 text-right">{{ r.quantity }}</td>
            <td class="px-3 py-2 text-right">{{ formatPrice(r.unit_price) }}</td>
            <td class="px-3 py-2 text-right">{{ r.fiscal_year }}</td>
            <td class="px-3 py-2"><span :class="statusClass(r.status_name)">{{ r.status_name }}</span></td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- Pagination -->
    <div class="flex items-center justify-between mt-3">
      <button :disabled="currentPage === 0" @click="currentPage--;load()" class="border rounded px-3 py-1 text-sm disabled:opacity-40 hover:bg-gray-50">← ก่อนหน้า</button>
      <span class="text-sm text-gray-600">หน้า {{ currentPage + 1 }} / {{ totalPages }}</span>
      <button :disabled="currentPage >= totalPages - 1" @click="currentPage++;load()" class="border rounded px-3 py-1 text-sm disabled:opacity-40 hover:bg-gray-50">ถัดไป →</button>
    </div>

    <!-- Detail modal -->
    <detail-modal v-if="selectedEqId" :eq-id="selectedEqId" @close="selectedEqId=null" @saved="load();selectedEqId=null" @deleted="load();selectedEqId=null" />
  </div>`
}

// ════════════════════════════════════════════════════════════════════════════
// AddPage
// ════════════════════════════════════════════════════════════════════════════
const AddPage = {
  components: { EquipmentForm },
  setup() {
    const emptyForm = () => ({ registration_no: '', name: '', description: null, brand: null, model: null,
      country_of_origin: null, quantity: 1, unit: null, unit_price: null, fiscal_year: null,
      acquisition_method_id: null, fund_type_id: null, status_id: null, building: null })
    const form = ref(emptyForm())

    async function save(andContinue = false) {
      try {
        const res = await api('POST', '/equipment', form.value)
        showToast(`เพิ่ม "${res.name}" สำเร็จ`)
        await loadLookups()
        if (andContinue) form.value = emptyForm()
        else goTo('search')
      } catch (e) { showToast(e.message, 'error') }
    }

    return { form, save }
  },
  template: `
  <div class="max-w-2xl mx-auto bg-white rounded-xl border p-6">
    <h2 class="text-xl font-bold mb-4">เพิ่มครุภัณฑ์ใหม่</h2>
    <equipment-form v-model="form" />
    <div class="flex justify-end gap-2 mt-5">
      <button @click="form = {registration_no:'',name:'',description:null,brand:null,model:null,country_of_origin:null,quantity:1,unit:null,unit_price:null,fiscal_year:null,acquisition_method_id:null,fund_type_id:null,status_id:null,building:null}" class="border rounded px-4 py-2 hover:bg-gray-50">ล้างข้อมูล</button>
      <button @click="save(true)" class="border border-blue-500 text-blue-600 rounded px-4 py-2 hover:bg-blue-50">บันทึกและเพิ่มต่อ</button>
      <button @click="save(false)" class="bg-blue-600 hover:bg-blue-700 text-white rounded px-4 py-2">บันทึก</button>
    </div>
  </div>`
}

// ════════════════════════════════════════════════════════════════════════════
// SettingsPage
// ════════════════════════════════════════════════════════════════════════════
const RESET_REQUIRED_PHRASE = 'ลบฐานข้อมูลครุภัณฑ์ทั้งหมด'

const SettingsPage = {
  setup() {
    const pwForm = reactive({ current_password: '', new_password: '', confirm_password: '' })
    const pwError = ref('')
    const isAdmin = computed(() => currentUser.value?.role === 'admin')

    // ── Reset-database multi-step state ───────────────────────────────────────
    // idle → warn (cause modal) → challenge (phrase+reason+pw form)
    //   → confirm (cooldown + final button) → done
    const resetStep = ref('idle')
    const resetForm = reactive({ current_password: '', reason: '', confirm_phrase: '' })
    const resetToken = ref(null)
    const expectedCount = ref(null)
    const cooldownRemaining = ref(0)
    const resetErr = ref('')
    const resetBusy = ref(false)
    let cooldownTimer = null

    const phraseOk = computed(() => resetForm.confirm_phrase === RESET_REQUIRED_PHRASE)
    const challengeReady = computed(() =>
      phraseOk.value && resetForm.reason.length >= 10 && resetForm.current_password.length > 0
    )

    function resetResetState() {
      if (cooldownTimer) { clearInterval(cooldownTimer); cooldownTimer = null }
      resetStep.value = 'idle'
      Object.assign(resetForm, { current_password: '', reason: '', confirm_phrase: '' })
      resetToken.value = null
      expectedCount.value = null
      cooldownRemaining.value = 0
      resetErr.value = ''
      resetBusy.value = false
    }

    async function changePassword() {
      pwError.value = ''
      try {
        await api('POST', '/auth/change-password', pwForm)
        showToast('เปลี่ยนรหัสผ่านสำเร็จ')
        Object.assign(pwForm, { current_password: '', new_password: '', confirm_password: '' })
      } catch (e) { pwError.value = e.message }
    }

    function openResetWarn() {
      if (!isAdmin.value) { showToast('เฉพาะผู้ดูแลระบบเท่านั้น', 'error'); return }
      resetResetState()
      resetStep.value = 'warn'
    }

    function goToChallenge() { resetErr.value = ''; resetStep.value = 'challenge' }

    async function submitResetRequest() {
      resetErr.value = ''
      if (!challengeReady.value) return
      resetBusy.value = true
      try {
        const res = await api('POST', '/users/admin/reset-database/request', {
          current_password: resetForm.current_password,
          reason: resetForm.reason,
        })
        resetToken.value = res.token
        expectedCount.value = res.expected_count
        cooldownRemaining.value = res.cooldown_seconds || 0
        resetStep.value = 'confirm'
        if (cooldownTimer) clearInterval(cooldownTimer)
        if (cooldownRemaining.value > 0) {
          cooldownTimer = setInterval(() => {
            cooldownRemaining.value -= 1
            if (cooldownRemaining.value <= 0) { clearInterval(cooldownTimer); cooldownTimer = null }
          }, 1000)
        }
      } catch (e) { resetErr.value = e.message }
      finally { resetBusy.value = false }
    }

    async function submitResetExecute() {
      resetErr.value = ''
      resetBusy.value = true
      try {
        const res = await api('POST', '/users/admin/reset-database/execute', {
          token: resetToken.value,
          confirm_phrase: resetForm.confirm_phrase,
          expected_count: expectedCount.value,
        })
        const fname = (res.snapshot_path || '').split('/').pop()
        showToast(`ลบสำเร็จ ${res.deleted} รายการ · snapshot: ${fname}`, 'warn')
        resetResetState()
      } catch (e) { resetErr.value = e.message }
      finally { resetBusy.value = false }
    }

    onUnmounted(() => {
      if (cooldownTimer) { clearInterval(cooldownTimer); cooldownTimer = null }
    })

    return {
      pwForm, pwError, changePassword, isAdmin,
      resetStep, resetForm, resetToken, expectedCount, cooldownRemaining,
      resetErr, resetBusy, phraseOk, challengeReady, RESET_REQUIRED_PHRASE,
      openResetWarn, goToChallenge, submitResetRequest, submitResetExecute,
      resetResetState,
    }
  },
  template: `
  <div class="max-w-lg mx-auto space-y-6">
    <div class="bg-white rounded-xl border p-6">
      <h2 class="text-lg font-bold mb-4">เปลี่ยนรหัสผ่าน</h2>
      <div v-if="pwError" class="bg-red-50 border border-red-300 text-red-700 rounded p-2 mb-3 text-sm">{{ pwError }}</div>
      <label class="block text-sm font-medium mb-1">รหัสผ่านปัจจุบัน</label>
      <input type="password" v-model="pwForm.current_password" class="w-full border rounded px-3 py-2 mb-3" />
      <label class="block text-sm font-medium mb-1">รหัสผ่านใหม่</label>
      <input type="password" v-model="pwForm.new_password" class="w-full border rounded px-3 py-2 mb-3" />
      <label class="block text-sm font-medium mb-1">ยืนยันรหัสผ่านใหม่</label>
      <input type="password" v-model="pwForm.confirm_password" class="w-full border rounded px-3 py-2 mb-4" />
      <button @click="changePassword" class="bg-blue-600 hover:bg-blue-700 text-white rounded px-4 py-2">เปลี่ยนรหัสผ่าน</button>
    </div>

    <div v-if="isAdmin" class="bg-white rounded-xl border-2 border-red-300 p-6">
      <h2 class="text-lg font-bold text-red-700 mb-2">รีเซ็ตฐานข้อมูล (อันตราย)</h2>
      <p class="text-sm text-gray-600 mb-3">
        ลบข้อมูลครุภัณฑ์และประวัติการย้ายทั้งหมดอย่างถาวร
        ระบบจะสำรอง snapshot ก่อนลบ แต่กรุณาใช้เฉพาะกรณีจำเป็นจริง ๆ
      </p>
      <button data-testid="open-reset-warn" @click="openResetWarn" class="bg-red-600 hover:bg-red-700 text-white rounded px-4 py-2">
        รีเซ็ตฐานข้อมูล…
      </button>
    </div>

    <!-- Step 1: warning modal -->
    <div v-if="resetStep === 'warn'" class="modal-backdrop" @click.self="resetResetState">
      <div class="modal-box max-w-md">
        <h3 class="text-xl font-bold text-red-700 mb-3">⚠️ กำลังจะลบข้อมูลทั้งหมด</h3>
        <p class="text-sm text-gray-700 mb-3">การกระทำนี้จะลบ <strong>ครุภัณฑ์ทุกชิ้น</strong> และ <strong>ประวัติการย้ายทั้งหมด</strong> อย่างถาวร</p>
        <p class="text-sm text-gray-700 mb-4">ระบบจะสำรอง snapshot เป็นไฟล์ <code>.json.gz</code> ก่อนลบ แต่การกู้คืนต้องดำเนินการเอง</p>
        <div class="flex justify-end gap-2">
          <button data-testid="reset-cancel-warn" @click="resetResetState" class="px-4 py-2 rounded bg-gray-200 hover:bg-gray-300" autofocus>ยกเลิก</button>
          <button data-testid="reset-go-challenge" @click="goToChallenge" class="px-4 py-2 rounded bg-red-600 hover:bg-red-700 text-white">ดำเนินการต่อ</button>
        </div>
      </div>
    </div>

    <!-- Step 2: challenge form -->
    <div v-if="resetStep === 'challenge'" class="modal-backdrop" @click.self="resetResetState">
      <div class="modal-box max-w-md">
        <h3 class="text-xl font-bold text-red-700 mb-3">ยืนยันตัวตนเพื่อขออนุมัติลบ</h3>
        <div v-if="resetErr" class="bg-red-50 border border-red-300 text-red-700 rounded p-2 mb-3 text-sm">{{ resetErr }}</div>

        <label class="block text-sm font-medium mb-1">
          พิมพ์วลีนี้ให้ตรงพอดี:
          <code class="block text-red-700 my-1">{{ RESET_REQUIRED_PHRASE }}</code>
        </label>
        <input data-testid="reset-phrase" v-model="resetForm.confirm_phrase" class="w-full border rounded px-3 py-2 mb-3"
               :class="phraseOk ? 'border-green-500' : 'border-red-300'" />

        <label class="block text-sm font-medium mb-1">
          เหตุผล <span class="text-xs text-gray-500">(อย่างน้อย 10 ตัวอักษร — บันทึกใน audit log)</span>
        </label>
        <textarea data-testid="reset-reason" v-model="resetForm.reason" rows="2" class="w-full border rounded px-3 py-2 mb-1"></textarea>
        <div class="text-xs text-gray-500 mb-3">{{ resetForm.reason.length }} / 10</div>

        <label class="block text-sm font-medium mb-1">ยืนยันรหัสผ่านของคุณ</label>
        <input data-testid="reset-password" type="password" v-model="resetForm.current_password" class="w-full border rounded px-3 py-2 mb-4" />

        <div class="flex justify-end gap-2">
          <button @click="resetResetState" class="px-4 py-2 rounded bg-gray-200 hover:bg-gray-300">ยกเลิก</button>
          <button data-testid="reset-submit-request" :disabled="!challengeReady || resetBusy"
                  @click="submitResetRequest"
                  class="px-4 py-2 rounded text-white"
                  :class="(!challengeReady || resetBusy) ? 'bg-gray-400 cursor-not-allowed' : 'bg-red-600 hover:bg-red-700'">
            ขออนุมัติลบ
          </button>
        </div>
      </div>
    </div>

    <!-- Step 3: cooldown + final confirm -->
    <div v-if="resetStep === 'confirm'" class="modal-backdrop" @click.self="resetResetState">
      <div class="modal-box max-w-md text-center">
        <h3 class="text-xl font-bold text-red-700 mb-3">ขั้นตอนสุดท้าย</h3>
        <p class="text-sm text-gray-700 mb-2">ระบบจะลบ</p>
        <div data-testid="reset-expected-count" class="text-4xl font-bold text-red-700 mb-3">{{ expectedCount }} รายการ</div>
        <p class="text-sm text-gray-500 mb-4">เมื่อกดยืนยัน · snapshot จะถูกสร้างให้อัตโนมัติก่อนลบ</p>
        <div v-if="resetErr" class="bg-red-50 border border-red-300 text-red-700 rounded p-2 mb-3 text-sm">{{ resetErr }}</div>
        <div v-if="cooldownRemaining > 0" data-testid="reset-cooldown" class="text-sm text-gray-600 mb-3">
          โปรดรออีก <strong>{{ cooldownRemaining }}</strong> วินาที
        </div>
        <div class="flex justify-center gap-2">
          <button @click="resetResetState" class="px-4 py-2 rounded bg-gray-200 hover:bg-gray-300">ยกเลิก</button>
          <button data-testid="reset-submit-execute" :disabled="cooldownRemaining > 0 || resetBusy"
                  @click="submitResetExecute"
                  class="px-4 py-2 rounded text-white"
                  :class="(cooldownRemaining > 0 || resetBusy) ? 'bg-gray-400 cursor-not-allowed' : 'bg-red-700 hover:bg-red-800'">
            ลบทันที
          </button>
        </div>
      </div>
    </div>
  </div>`
}

// ════════════════════════════════════════════════════════════════════════════
// AdminPage (user management)
// ════════════════════════════════════════════════════════════════════════════
const AdminPage = {
  setup() {
    const userList = ref([])
    const showAddModal = ref(false)
    const editTarget = ref(null)
    const editForm = reactive({ role: 'user', display_name: '' })
    const addForm = reactive({ username: '', password: '', role: 'user', display_name: '' })
    const resetPwTarget = ref(null)
    const newPw = ref('')
    const adminCurrentPw = ref('')
    const showNewPw = ref(false)
    const selfId = computed(() => currentUser.value?.id)

    async function loadUsers() {
      userList.value = await api('GET', '/users') || []
    }

    async function createUser() {
      if (!addForm.username.trim()) { showToast('กรุณากรอกชื่อผู้ใช้', 'error'); return }
      if (!addForm.password) { showToast('กรุณากรอกรหัสผ่าน', 'error'); return }
      try {
        await api('POST', '/users', { ...addForm, display_name: addForm.display_name || null })
        showToast('เพิ่มผู้ใช้สำเร็จ')
        showAddModal.value = false
        Object.assign(addForm, { username: '', password: '', role: 'user', display_name: '' })
        await loadUsers()
      } catch (e) { showToast(e.message, 'error') }
    }

    function openEdit(u) {
      editTarget.value = u
      editForm.role = u.role
      editForm.display_name = u.display_name || ''
    }

    async function saveEdit() {
      try {
        await api('PUT', `/users/${editTarget.value.id}`, {
          role: editForm.role,
          display_name: editForm.display_name || null,
        })
        showToast('บันทึกสำเร็จ')
        editTarget.value = null
        await loadUsers()
      } catch (e) { showToast(e.message, 'error') }
    }

    async function toggleActive(u) {
      const action = u.is_active ? 'ปิดใช้งาน' : 'เปิดใช้งาน'
      if (!confirm(`${action}บัญชี "${u.username}" ใช่หรือไม่?`)) return
      try {
        await api('PUT', `/users/${u.id}`, { is_active: !u.is_active })
        showToast(`${action}แล้ว`, 'warn')
        await loadUsers()
      } catch (e) { showToast(e.message, 'error') }
    }

    async function doResetPw() {
      if (!adminCurrentPw.value) { showToast('กรุณากรอกรหัสผ่านปัจจุบันของคุณ', 'error'); return }
      if (!newPw.value) { showToast('กรุณากรอกรหัสผ่านใหม่', 'error'); return }
      try {
        await api('POST', `/users/${resetPwTarget.value.id}/reset-password`,
                  { current_password: adminCurrentPw.value, new_password: newPw.value })
        showToast('รีเซ็ตรหัสผ่านสำเร็จ')
        resetPwTarget.value = null; newPw.value = ''; adminCurrentPw.value = ''; showNewPw.value = false
      } catch (e) { showToast(e.message, 'error') }
    }

    onMounted(loadUsers)
    return { userList, selfId, showAddModal, addForm, editTarget, editForm,
             resetPwTarget, newPw, adminCurrentPw, showNewPw,
             createUser, openEdit, saveEdit, toggleActive, doResetPw }
  },
  template: `
  <div>
    <div class="flex justify-between items-center mb-4">
      <h2 class="text-xl font-bold">จัดการผู้ใช้</h2>
      <button @click="showAddModal=true" class="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded text-sm">+ เพิ่มผู้ใช้</button>
    </div>
    <div class="bg-white rounded-xl border overflow-x-auto">
      <table class="w-full text-sm">
        <thead class="bg-gray-100 text-gray-600 uppercase text-xs"><tr>
          <th class="px-4 py-3 text-left">ชื่อผู้ใช้</th>
          <th class="px-4 py-3 text-left">ชื่อแสดง</th>
          <th class="px-4 py-3 text-left">บทบาท</th>
          <th class="px-4 py-3 text-left">สถานะ</th>
          <th class="px-4 py-3 text-left">รหัสผ่าน</th>
          <th class="px-4 py-3 text-left">จัดการ</th>
        </tr></thead>
        <tbody>
          <tr v-for="u in userList" :key="u.id" :class="['border-t', !u.is_active ? 'opacity-50' : '']">
            <td class="px-4 py-3 font-mono font-medium">{{ u.username }}</td>
            <td class="px-4 py-3 text-gray-600">{{ u.display_name || '—' }}</td>
            <td class="px-4 py-3">
              <span :class="['px-2 py-0.5 rounded-full text-xs font-semibold',
                u.role==='admin' ? 'bg-purple-100 text-purple-700' : 'bg-gray-100 text-gray-600']">
                {{ u.role === 'admin' ? 'ผู้ดูแลระบบ' : 'ผู้ใช้' }}
              </span>
            </td>
            <td class="px-4 py-3">
              <span :class="['px-2 py-0.5 rounded-full text-xs font-semibold',
                u.is_active ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-500']">
                {{ u.is_active ? 'ใช้งาน' : 'ปิดใช้งาน' }}
              </span>
            </td>
            <td class="px-4 py-3">
              <span v-if="u.force_change_pw" class="px-2 py-0.5 rounded-full text-xs bg-yellow-100 text-yellow-700">ต้องเปลี่ยน</span>
              <span v-else class="text-gray-400 text-xs">ปกติ</span>
            </td>
            <td class="px-4 py-3">
              <div class="flex gap-1 flex-wrap">
                <button @click="openEdit(u)"
                  class="text-xs border rounded px-2 py-1 hover:bg-blue-50 hover:border-blue-300 text-blue-600">แก้ไข</button>
                <button v-if="u.id !== selfId" @click="toggleActive(u)"
                  :class="['text-xs border rounded px-2 py-1',
                    u.is_active ? 'hover:bg-red-50 hover:border-red-300 text-red-500' : 'hover:bg-green-50 hover:border-green-300 text-green-600']">
                  {{ u.is_active ? 'ปิด' : 'เปิด' }}
                </button>
                <button @click="resetPwTarget=u; newPw=''; adminCurrentPw=''; showNewPw=false"
                  class="text-xs border rounded px-2 py-1 hover:bg-orange-50 hover:border-orange-300 text-orange-600">รีเซ็ต PW</button>
              </div>
            </td>
          </tr>
          <tr v-if="userList.length===0"><td colspan="6" class="text-center py-8 text-gray-400">ไม่พบข้อมูลผู้ใช้</td></tr>
        </tbody>
      </table>
    </div>

    <!-- Add user modal -->
    <div v-if="showAddModal" class="modal-backdrop" @click.self="showAddModal=false">
      <div class="modal-box max-w-sm">
        <h3 class="font-bold text-lg mb-4">เพิ่มผู้ใช้ใหม่</h3>
        <label class="block text-sm font-medium mb-1">ชื่อผู้ใช้ <span class="text-red-500">*</span></label>
        <input v-model="addForm.username" class="w-full border rounded px-3 py-2 mb-3" placeholder="username" />
        <label class="block text-sm font-medium mb-1">รหัสผ่านเริ่มต้น <span class="text-red-500">*</span></label>
        <input type="password" v-model="addForm.password" class="w-full border rounded px-3 py-2 mb-3" />
        <label class="block text-sm font-medium mb-1">บทบาท</label>
        <select v-model="addForm.role" class="w-full border rounded px-3 py-2 mb-3">
          <option value="user">ผู้ใช้ (user)</option>
          <option value="admin">ผู้ดูแลระบบ (admin)</option>
        </select>
        <label class="block text-sm font-medium mb-1">ชื่อแสดง</label>
        <input v-model="addForm.display_name" class="w-full border rounded px-3 py-2 mb-4" placeholder="ชื่อ-นามสกุล (ไม่จำเป็น)" />
        <p class="text-xs text-gray-500 mb-4">ผู้ใช้จะต้องเปลี่ยนรหัสผ่านเมื่อล็อกอินครั้งแรก</p>
        <div class="flex justify-end gap-2">
          <button @click="showAddModal=false" class="border rounded px-4 py-2 hover:bg-gray-50">ยกเลิก</button>
          <button @click="createUser" class="bg-blue-600 hover:bg-blue-700 text-white rounded px-4 py-2">สร้างบัญชี</button>
        </div>
      </div>
    </div>

    <!-- Edit user modal -->
    <div v-if="editTarget" class="modal-backdrop" @click.self="editTarget=null">
      <div class="modal-box max-w-sm">
        <h3 class="font-bold text-lg mb-1">แก้ไขผู้ใช้</h3>
        <p class="text-sm text-gray-500 mb-4">บัญชี: <b class="font-mono">{{ editTarget.username }}</b></p>
        <label class="block text-sm font-medium mb-1">บทบาท</label>
        <select v-model="editForm.role" class="w-full border rounded px-3 py-2 mb-3">
          <option value="user">ผู้ใช้ (user)</option>
          <option value="admin">ผู้ดูแลระบบ (admin)</option>
        </select>
        <label class="block text-sm font-medium mb-1">ชื่อแสดง</label>
        <input v-model="editForm.display_name" class="w-full border rounded px-3 py-2 mb-4" placeholder="ชื่อ-นามสกุล" />
        <div class="flex justify-end gap-2">
          <button @click="editTarget=null" class="border rounded px-4 py-2 hover:bg-gray-50">ยกเลิก</button>
          <button @click="saveEdit" class="bg-blue-600 hover:bg-blue-700 text-white rounded px-4 py-2">บันทึก</button>
        </div>
      </div>
    </div>

    <!-- Reset PW modal -->
    <div v-if="resetPwTarget" class="modal-backdrop" @click.self="resetPwTarget=null">
      <div class="modal-box max-w-sm">
        <h3 class="font-bold text-lg mb-1">รีเซ็ตรหัสผ่าน</h3>
        <p class="text-sm text-gray-500 mb-4">บัญชี: <b class="font-mono">{{ resetPwTarget.username }}</b></p>
        <label class="block text-sm font-medium mb-1">รหัสผ่านปัจจุบันของคุณ (admin) <span class="text-red-500">*</span></label>
        <input type="password" v-model="adminCurrentPw"
          class="w-full border rounded px-3 py-2 mb-3" placeholder="ยืนยันรหัสผ่านของคุณก่อนรีเซ็ตของผู้อื่น" />
        <label class="block text-sm font-medium mb-1">รหัสผ่านใหม่ <span class="text-red-500">*</span></label>
        <div class="relative mb-4">
          <input :type="showNewPw ? 'text' : 'password'" v-model="newPw"
            class="w-full border rounded px-3 py-2 pr-16" placeholder="รหัสผ่านใหม่" />
          <button type="button" @click="showNewPw=!showNewPw"
            class="absolute right-2 top-1/2 -translate-y-1/2 text-xs text-gray-400 hover:text-gray-600">
            {{ showNewPw ? 'ซ่อน' : 'แสดง' }}
          </button>
        </div>
        <p class="text-xs text-gray-500 mb-4">ผู้ใช้จะต้องเปลี่ยนรหัสผ่านเมื่อล็อกอินครั้งถัดไป</p>
        <div class="flex justify-end gap-2">
          <button @click="resetPwTarget=null" class="border rounded px-4 py-2 hover:bg-gray-50">ยกเลิก</button>
          <button @click="doResetPw" class="bg-orange-500 hover:bg-orange-600 text-white rounded px-4 py-2">รีเซ็ต</button>
        </div>
      </div>
    </div>
  </div>`
}

// ════════════════════════════════════════════════════════════════════════════
// AuditLogPage (admin)
// ════════════════════════════════════════════════════════════════════════════
const AUDIT_ACTION_LABELS = {
  login: 'เข้าสู่ระบบ',
  login_fail: 'เข้าระบบล้มเหลว',
  logout: 'ออกจากระบบ',
  refresh_fail: 'Refresh token ล้มเหลว',
  change_password: 'เปลี่ยนรหัสผ่าน',
  reset_password: 'รีเซ็ตรหัสผ่าน',
  create: 'สร้าง',
  update: 'แก้ไข',
  delete: 'ลบ',
  deactivate: 'ปิดใช้งาน',
  import: 'นำเข้า',
  reset_db: 'รีเซ็ตฐานข้อมูล',
  audit_purge: 'ล้าง log เก่า',
}
const AUDIT_ACTION_COLORS = {
  login: 'bg-green-100 text-green-700',
  login_fail: 'bg-orange-100 text-orange-700',
  logout: 'bg-gray-100 text-gray-600',
  refresh_fail: 'bg-orange-100 text-orange-700',
  change_password: 'bg-yellow-100 text-yellow-700',
  reset_password: 'bg-yellow-100 text-yellow-700',
  create: 'bg-blue-100 text-blue-700',
  update: 'bg-cyan-100 text-cyan-700',
  delete: 'bg-red-100 text-red-600',
  deactivate: 'bg-red-100 text-red-600',
  import: 'bg-purple-100 text-purple-700',
  reset_db: 'bg-red-100 text-red-600',
  audit_purge: 'bg-red-100 text-red-600',
}
const AUDIT_ENTITY_LABELS = { equipment: 'ครุภัณฑ์', user: 'ผู้ใช้' }

const AuditLogPage = {
  setup() {
    const rows = ref([])
    const total = ref(0)
    const totalPages = ref(1)
    const page = ref(0)
    const limit = ref(50)
    const loading = ref(false)
    const filters = reactive({ user_id: '', action: '', start_date: '', end_date: '' })
    const detailTarget = ref(null)
    const purgeOpen = ref(false)
    const purgeDays = ref(365)
    const purgeConfirm = ref('')

    function actionLabel(a) { return AUDIT_ACTION_LABELS[a] || a }
    function actionColor(a) { return AUDIT_ACTION_COLORS[a] || 'bg-gray-100 text-gray-600' }
    function entityLabel(e) { return e ? (AUDIT_ENTITY_LABELS[e] || e) : '—' }
    function formatTs(iso) {
      if (!iso) return '—'
      const d = new Date(iso)
      return isNaN(d) ? iso : d.toLocaleString('th-TH', { dateStyle: 'short', timeStyle: 'medium' })
    }

    async function load() {
      loading.value = true
      try {
        const qs = new URLSearchParams({ page: page.value, limit: limit.value })
        for (const [k, v] of Object.entries(filters)) if (v) qs.append(k, v)
        const data = await api('GET', '/admin/audit-log?' + qs.toString())
        if (!data) return
        rows.value = data.rows || []
        total.value = data.total || 0
        totalPages.value = data.total_pages || 1
        page.value = data.page || 0
      } catch (e) { showToast(e.message, 'error') }
      finally { loading.value = false }
    }

    function clearFilters() {
      filters.user_id = ''; filters.action = ''; filters.start_date = ''; filters.end_date = ''
      page.value = 0
      load()
    }

    function applyFilters() { page.value = 0; load() }

    async function exportCsv() {
      const qs = new URLSearchParams()
      for (const [k, v] of Object.entries(filters)) if (v) qs.append(k, v)
      const url = '/api/admin/audit-log/export' + (qs.toString() ? '?' + qs.toString() : '')
      try {
        const res = await fetch(url, { credentials: 'include' })
        if (res.status === 401) { await handleUnauthorized(); return }
        if (!res.ok) {
          const err = await res.json().catch(() => ({}))
          showToast(err.detail || `Export failed (${res.status})`, 'error'); return
        }
        const blob = await res.blob()
        const disp = res.headers.get('content-disposition') || ''
        const m = disp.match(/filename\*?=(?:UTF-8'')?([^;]+)/i)
        const filename = m ? decodeURIComponent(m[1].replace(/^"|"$/g, '')) : 'audit.csv'
        const link = document.createElement('a')
        link.href = URL.createObjectURL(blob)
        link.download = filename
        link.click()
        URL.revokeObjectURL(link.href)
      } catch (e) { showToast(e.message, 'error') }
    }

    async function doPurge() {
      if (purgeConfirm.value !== 'ยืนยัน') { showToast('กรุณากรอก "ยืนยัน"', 'error'); return }
      try {
        const res = await api('POST', '/admin/audit-log/purge', {
          confirm_word: purgeConfirm.value,
          older_than_days: parseInt(purgeDays.value) || 365,
        })
        showToast(`ลบ log เก่า ${res.deleted} รายการ`, 'warn')
        purgeConfirm.value = ''
        purgeOpen.value = false
        page.value = 0
        await load()
      } catch (e) { showToast(e.message, 'error') }
    }

    onMounted(load)
    return { rows, total, totalPages, page, limit, loading, filters,
             detailTarget, purgeOpen, purgeDays, purgeConfirm,
             actionLabel, actionColor, entityLabel, formatTs,
             load, applyFilters, clearFilters, exportCsv, doPurge,
             AUDIT_ACTION_LABELS }
  },
  template: `
  <div>
    <div class="flex justify-between items-center mb-4">
      <h2 class="text-xl font-bold">บันทึกกิจกรรม</h2>
      <div class="flex gap-2">
        <button @click="exportCsv" class="border border-green-300 text-green-700 hover:bg-green-50 rounded px-3 py-1.5 text-sm">Export CSV</button>
        <button @click="purgeOpen = !purgeOpen" class="border border-red-300 text-red-600 hover:bg-red-50 rounded px-3 py-1.5 text-sm">ล้าง log เก่า</button>
      </div>
    </div>

    <!-- Filter bar -->
    <div class="bg-white border rounded-xl p-3 mb-4 grid grid-cols-1 md:grid-cols-5 gap-2 items-end">
      <div>
        <label class="block text-xs font-medium mb-1">การดำเนินการ</label>
        <select v-model="filters.action" class="w-full border rounded px-2 py-1.5 text-sm">
          <option value="">— ทั้งหมด —</option>
          <option v-for="(label, key) in AUDIT_ACTION_LABELS" :key="key" :value="key">{{ label }}</option>
        </select>
      </div>
      <div>
        <label class="block text-xs font-medium mb-1">User ID</label>
        <input type="number" min="1" v-model="filters.user_id" class="w-full border rounded px-2 py-1.5 text-sm" placeholder="ทั้งหมด" />
      </div>
      <div>
        <label class="block text-xs font-medium mb-1">ตั้งแต่</label>
        <input type="date" v-model="filters.start_date" class="w-full border rounded px-2 py-1.5 text-sm" />
      </div>
      <div>
        <label class="block text-xs font-medium mb-1">ถึง</label>
        <input type="date" v-model="filters.end_date" class="w-full border rounded px-2 py-1.5 text-sm" />
      </div>
      <div class="flex gap-2">
        <button @click="applyFilters" class="flex-1 bg-blue-600 hover:bg-blue-700 text-white rounded px-3 py-1.5 text-sm">ค้นหา</button>
        <button @click="clearFilters" class="border rounded px-2 py-1.5 text-sm hover:bg-gray-50">ล้าง</button>
      </div>
    </div>

    <!-- Table -->
    <div class="bg-white rounded-xl border overflow-x-auto">
      <table class="w-full text-sm">
        <thead class="bg-gray-100 text-gray-600 uppercase text-xs"><tr>
          <th class="px-4 py-3 text-left">เวลา</th>
          <th class="px-4 py-3 text-left">ผู้ใช้</th>
          <th class="px-4 py-3 text-left">การดำเนินการ</th>
          <th class="px-4 py-3 text-left">เป้าหมาย</th>
          <th class="px-4 py-3 text-left">รายละเอียด</th>
        </tr></thead>
        <tbody>
          <tr v-if="loading"><td colspan="5" class="text-center py-8 text-gray-400">กำลังโหลด...</td></tr>
          <tr v-else-if="rows.length === 0"><td colspan="5" class="text-center py-8 text-gray-400">ไม่พบบันทึก</td></tr>
          <tr v-else v-for="r in rows" :key="r.id" class="border-t">
            <td class="px-4 py-2 whitespace-nowrap text-gray-700">{{ formatTs(r.created_at) }}</td>
            <td class="px-4 py-2 font-mono">{{ r.user_username || (r.user_id ? '#' + r.user_id : '—') }}</td>
            <td class="px-4 py-2">
              <span :class="['px-2 py-0.5 rounded-full text-xs font-semibold', actionColor(r.action)]">
                {{ actionLabel(r.action) }}
              </span>
            </td>
            <td class="px-4 py-2 text-gray-600">
              <span v-if="r.entity">{{ entityLabel(r.entity) }}<span v-if="r.entity_id">#{{ r.entity_id }}</span></span>
              <span v-else class="text-gray-400">—</span>
            </td>
            <td class="px-4 py-2">
              <button v-if="r.detail" @click="detailTarget = r" class="text-xs text-blue-600 hover:underline">ดูรายละเอียด</button>
              <span v-else class="text-gray-400 text-xs">—</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- Pagination -->
    <div class="flex items-center justify-between mt-3 text-sm text-gray-600">
      <div>ทั้งหมด {{ total }} รายการ</div>
      <div class="flex items-center gap-2">
        <button :disabled="page === 0" @click="page--;load()" class="border rounded px-3 py-1 disabled:opacity-40 hover:bg-gray-50">← ก่อนหน้า</button>
        <span>หน้า {{ page + 1 }} / {{ totalPages }}</span>
        <button :disabled="page >= totalPages - 1" @click="page++;load()" class="border rounded px-3 py-1 disabled:opacity-40 hover:bg-gray-50">ถัดไป →</button>
      </div>
    </div>

    <!-- Purge modal -->
    <div v-if="purgeOpen" class="modal-backdrop" @click.self="purgeOpen=false">
      <div class="modal-box max-w-sm">
        <h3 class="font-bold text-lg mb-2">ล้าง log เก่า</h3>
        <p class="text-sm text-gray-600 mb-3">ลบบันทึกที่เก่ากว่าจำนวนวันที่กำหนด (ขั้นต่ำ 30 วัน)</p>
        <label class="block text-sm font-medium mb-1">เก่ากว่า (วัน)</label>
        <input type="number" v-model="purgeDays" min="30" max="3650" class="w-full border rounded px-3 py-2 mb-3" />
        <label class="block text-sm font-medium mb-1">พิมพ์ "ยืนยัน" เพื่อยืนยัน</label>
        <input v-model="purgeConfirm" placeholder="ยืนยัน" class="w-full border rounded px-3 py-2 mb-4" />
        <div class="flex justify-end gap-2">
          <button @click="purgeOpen=false" class="border rounded px-4 py-2 hover:bg-gray-50">ยกเลิก</button>
          <button @click="doPurge" class="bg-red-600 hover:bg-red-700 text-white rounded px-4 py-2">ลบ</button>
        </div>
      </div>
    </div>

    <!-- Detail modal -->
    <div v-if="detailTarget" class="modal-backdrop" @click.self="detailTarget=null">
      <div class="modal-box max-w-lg">
        <h3 class="font-bold text-lg mb-2">รายละเอียดบันทึก #{{ detailTarget.id }}</h3>
        <p class="text-sm text-gray-500 mb-3">{{ formatTs(detailTarget.created_at) }} · {{ actionLabel(detailTarget.action) }}</p>
        <table class="w-full text-sm border-collapse">
          <tbody>
            <tr v-for="(v, k) in detailTarget.detail" :key="k" class="border-b">
              <td class="px-2 py-1.5 font-medium text-gray-600 align-top" style="width:30%">{{ k }}</td>
              <td class="px-2 py-1.5 text-gray-800 break-all">
                <pre v-if="typeof v === 'object'" class="whitespace-pre-wrap font-mono text-xs">{{ JSON.stringify(v, null, 2) }}</pre>
                <span v-else>{{ v }}</span>
              </td>
            </tr>
          </tbody>
        </table>
        <div class="flex justify-end mt-4">
          <button @click="detailTarget=null" class="border rounded px-4 py-2 hover:bg-gray-50">ปิด</button>
        </div>
      </div>
    </div>
  </div>`
}

// ════════════════════════════════════════════════════════════════════════════
// ImportPage
// ════════════════════════════════════════════════════════════════════════════
const ImportPage = {
  setup() {
    const selectedFile = ref(null)
    const preview = ref([])
    const previewCols = ref([])
    const previewTotal = ref(0)
    const loading = ref(false)
    const importResult = ref(null)
    const dragging = ref(false)

    function setFile(file) {
      if (!file) return
      selectedFile.value = file
      preview.value = []; previewCols.value = []; previewTotal.value = 0; importResult.value = null
      doPreview()
    }

    function onFileChange(e) { setFile(e.target.files[0] || null) }

    function onDrop(e) {
      dragging.value = false
      const file = e.dataTransfer.files[0]
      if (file && /\.(xlsx|xls|xlsm)$/i.test(file.name)) setFile(file)
      else if (file) showToast('รองรับเฉพาะไฟล์ .xls, .xlsx, .xlsm', 'error')
    }

    async function doPreview() {
      if (!selectedFile.value || loading.value) return
      loading.value = true
      try {
        const fd = new FormData()
        fd.append('file', selectedFile.value)
        const res = await fetch('/api/import/preview', { method: 'POST', body: fd, credentials: 'include' })
        if (res.status === 401) { await handleUnauthorized(); return }
        const data = await res.json()
        if (!res.ok) throw new Error(data.detail || `Error ${res.status}`)
        preview.value = data.rows
        previewTotal.value = data.total
        previewCols.value = data.rows.length > 0 ? Object.keys(data.rows[0]) : []
      } catch(e) { showToast(e.message, 'error') }
      finally { loading.value = false }
    }

    async function doImport() {
      if (!selectedFile.value || !previewTotal.value || loading.value) return
      if (!confirm(`นำเข้าข้อมูลทั้งหมด ${previewTotal.value.toLocaleString()} แถว ใช่หรือไม่?`)) return
      loading.value = true
      importResult.value = null
      try {
        const fd = new FormData()
        fd.append('file', selectedFile.value)
        const res = await fetch('/api/import', { method: 'POST', body: fd, credentials: 'include' })
        if (res.status === 401) { await handleUnauthorized(); return }
        const data = await res.json()
        if (!res.ok) throw new Error(data.detail || `Error ${res.status}`)
        importResult.value = data
        await loadLookups()
        const skipDetail = []
        if (data.skipped_file) skipDetail.push(`ซ้ำในไฟล์ ${data.skipped_file.toLocaleString()}`)
        if (data.skipped_db)   skipDetail.push(`ซ้ำในระบบ ${data.skipped_db.toLocaleString()}`)
        const suffix = skipDetail.length ? `  (${skipDetail.join(', ')})` : ''
        showToast(`นำเข้าสำเร็จ ${data.imported.toLocaleString()} รายการ${suffix}`)
      } catch(e) { showToast(e.message, 'error') }
      finally { loading.value = false }
    }

    return { selectedFile, preview, previewCols, previewTotal, loading, importResult,
             dragging, onFileChange, onDrop, doPreview, doImport }
  },
  template: `
  <div class="max-w-5xl mx-auto">
    <h2 class="text-xl font-bold mb-4">นำเข้าข้อมูลจาก Excel</h2>
    <div class="bg-white rounded-xl border p-6 mb-4">

      <!-- Drag-and-drop zone -->
      <div
        @dragover.prevent="dragging=true"
        @dragleave.prevent="dragging=false"
        @drop.prevent="onDrop($event)"
        :class="['border-2 border-dashed rounded-lg p-8 text-center mb-4 transition-colors cursor-pointer',
                 dragging ? 'border-blue-500 bg-blue-50' : 'border-gray-300 hover:border-blue-400 hover:bg-gray-50']"
      >
        <div class="text-4xl mb-2">📂</div>
        <p class="text-gray-600 mb-1 font-medium">ลากไฟล์ Excel มาวางที่นี่</p>
        <p class="text-gray-400 text-sm mb-3">รองรับ  .xls  •  .xlsx  •  .xlsm</p>
        <label class="cursor-pointer inline-block bg-gray-100 hover:bg-gray-200 px-4 py-2 rounded text-sm font-medium border">
          📁 เลือกไฟล์
          <input type="file" accept=".xlsx,.xls,.xlsm" @change="onFileChange" class="hidden" />
        </label>
      </div>

      <!-- Selected file + import button -->
      <div v-if="selectedFile" class="flex items-center justify-between flex-wrap gap-3">
        <div class="text-sm text-blue-700 font-medium">
          ไฟล์: {{ selectedFile.name }}
          <span v-if="loading" class="ml-2 text-gray-400 font-normal">กำลังประมวลผล...</span>
          <span v-else-if="previewTotal" class="ml-2 text-gray-500 font-normal">(พบ {{ previewTotal.toLocaleString() }} แถว)</span>
        </div>
        <button @click="doImport" :disabled="loading || !previewTotal"
          class="bg-green-600 hover:bg-green-700 text-white rounded px-5 py-2 font-medium disabled:opacity-40 whitespace-nowrap">
          {{ loading ? 'กำลังนำเข้า...' : 'นำเข้าข้อมูล' }}
        </button>
      </div>
    </div>

    <!-- Preview table -->
    <div v-if="preview.length" class="bg-white rounded-xl border p-4 mb-4">
      <h3 class="font-semibold mb-2 text-gray-700">
        ตัวอย่างข้อมูล (10 แถวแรก)  —  พบทั้งหมด {{ previewTotal.toLocaleString() }} รายการ
      </h3>
      <div class="overflow-x-auto">
        <table class="text-xs border-collapse">
          <thead class="bg-gray-100"><tr>
            <th v-for="col in previewCols" :key="col" class="px-2 py-1 text-left whitespace-nowrap border font-medium">{{ col }}</th>
          </tr></thead>
          <tbody>
            <tr v-for="(row, i) in preview" :key="i" :class="i%2===0?'':'bg-gray-50'">
              <td v-for="col in previewCols" :key="col" class="px-2 py-1 whitespace-nowrap border">{{ row[col] ?? '' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Import result -->
    <div v-if="importResult" class="bg-white rounded-xl border p-4">
      <h3 class="font-semibold mb-3">ผลการนำเข้า</h3>
      <p class="text-green-700 mb-1">✓  นำเข้าสำเร็จ: <b>{{ importResult.imported.toLocaleString() }}</b> รายการ</p>
      <template v-if="importResult.skipped_file">
        <p class="text-orange-600 mb-1">↷  ซ้ำในไฟล์: <b>{{ importResult.skipped_file.toLocaleString() }}</b> รายการ (เลขทะเบียนเดียวกันปรากฏ &gt;1 ครั้ง)</p>
      </template>
      <template v-if="importResult.skipped_db">
        <p class="text-orange-600 mb-1">↷  ซ้ำในระบบ: <b>{{ importResult.skipped_db.toLocaleString() }}</b> รายการ (มีอยู่ใน database แล้ว)</p>
      </template>
      <p v-if="importResult.errors.length" class="text-red-600 mb-1">✕  ข้อผิดพลาด: <b>{{ importResult.errors.length }}</b> รายการ</p>
      <div v-if="importResult.skipped_list?.length" class="mt-3 text-sm">
        <p class="font-medium text-gray-700 mb-1">รายการที่ข้าม:</p>
        <ul class="list-disc list-inside max-h-32 overflow-y-auto text-gray-600 bg-gray-50 rounded p-2">
          <li v-for="s in importResult.skipped_list" :key="s">{{ s }}</li>
        </ul>
      </div>
      <div v-if="importResult.errors.length" class="mt-3 text-sm">
        <p class="font-medium text-red-700 mb-1">ข้อผิดพลาด:</p>
        <ul class="list-disc list-inside max-h-32 overflow-y-auto text-red-700 bg-red-50 rounded p-2">
          <li v-for="e in importResult.errors" :key="e">{{ e }}</li>
        </ul>
      </div>
      <div v-if="importResult.parse_warnings?.length" class="mt-3 text-sm">
        <p class="font-medium text-yellow-700 mb-1">คำเตือนการแปลงข้อมูล ({{ importResult.parse_warnings.length }} รายการ):</p>
        <ul class="list-disc list-inside max-h-32 overflow-y-auto text-yellow-800 bg-yellow-50 rounded p-2">
          <li v-for="w in importResult.parse_warnings" :key="w">{{ w }}</li>
        </ul>
      </div>
    </div>
  </div>`
}

// ════════════════════════════════════════════════════════════════════════════
// ExportPage
// ════════════════════════════════════════════════════════════════════════════
const ExportPage = {
  setup() {
    const fmt = ref('xlsx')
    const q = ref('')
    const filename = ref('')
    const filters = reactive({ fiscal_year: null, status_id: null, acquisition_method_id: null, fund_type_id: null })
    const loading = ref(false)
    const exportCount = ref(null)

    function _buildParams() {
      const p = new URLSearchParams()
      if (q.value) p.append('q', q.value)
      if (filters.fiscal_year) p.append('fiscal_year', filters.fiscal_year)
      if (filters.status_id) p.append('status_id', filters.status_id)
      if (filters.acquisition_method_id) p.append('acquisition_method_id', filters.acquisition_method_id)
      if (filters.fund_type_id) p.append('fund_type_id', filters.fund_type_id)
      return p
    }

    async function fetchCount() {
      const p = _buildParams(); p.append('limit', 1)
      const data = await api('GET', `/equipment?${p}`)
      if (data) exportCount.value = data.total
    }

    watch([q, () => filters.fiscal_year, () => filters.status_id,
           () => filters.acquisition_method_id, () => filters.fund_type_id], fetchCount)
    onMounted(fetchCount)

    async function download() {
      loading.value = true
      try {
        const params = _buildParams()
        params.append('fmt', fmt.value)
        const res = await fetch(`/api/export?${params}`, { credentials: 'include' })
        if (res.status === 401) { await handleUnauthorized(); return }
        if (!res.ok) { const d = await res.json(); throw new Error(d.detail || 'Error') }

        const blob = await res.blob()
        const disp = res.headers.get('Content-Disposition') || ''
        const m = disp.match(/filename\*=UTF-8''(.+)/)
        const serverName = m ? decodeURIComponent(m[1]) : `export.${fmt.value}`
        const userFile = filename.value.trim()
        const downloadName = userFile
          ? (/\.(xlsx|csv)$/i.test(userFile) ? userFile : `${userFile}.${fmt.value}`)
          : serverName
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url; a.download = downloadName; a.click()
        URL.revokeObjectURL(url)
        showToast('ดาวน์โหลดสำเร็จ')
      } catch(e) { showToast(e.message, 'error') }
      loading.value = false
    }

    return { fmt, q, filename, filters, loading, exportCount, lookups, download }
  },
  template: `
  <div class="max-w-lg mx-auto">
    <h2 class="text-xl font-bold mb-4">ส่งออกข้อมูล</h2>
    <div class="bg-white rounded-xl border p-6 space-y-4">

      <!-- Filters -->
      <div>
        <label class="block text-sm font-medium mb-1">กรองข้อมูล</label>
        <div class="grid grid-cols-2 gap-2">
          <div>
            <label class="block text-xs font-medium mb-1">ปีงบประมาณ</label>
            <select v-model="filters.fiscal_year" class="border rounded px-2 py-1 text-sm w-full">
              <option :value="null">ทั้งหมด</option>
              <option v-for="y in lookups.fiscal_years" :key="y" :value="y">{{ y }}</option>
            </select>
          </div>
          <div>
            <label class="block text-xs font-medium mb-1">สถานะ</label>
            <select v-model="filters.status_id" class="border rounded px-2 py-1 text-sm w-full">
              <option :value="null">ทั้งหมด</option>
              <option v-for="s in lookups.statuses" :key="s.id" :value="s.id">{{ s.name }}</option>
            </select>
          </div>
          <div>
            <label class="block text-xs font-medium mb-1">วิธีได้มา</label>
            <select v-model="filters.acquisition_method_id" class="border rounded px-2 py-1 text-sm w-full">
              <option :value="null">ทั้งหมด</option>
              <option v-for="a in lookups.acquisition_methods" :key="a.id" :value="a.id">{{ a.name }}</option>
            </select>
          </div>
          <div>
            <label class="block text-xs font-medium mb-1">ประเภทเงิน</label>
            <select v-model="filters.fund_type_id" class="border rounded px-2 py-1 text-sm w-full">
              <option :value="null">ทั้งหมด</option>
              <option v-for="f in lookups.fund_types" :key="f.id" :value="f.id">{{ f.name }}</option>
            </select>
          </div>
        </div>
        <div class="mt-2">
          <label class="block text-xs font-medium mb-1">ค้นหา (ไม่บังคับ)</label>
          <input v-model="q" placeholder="เลขทะเบียน ชื่อ ยี่ห้อ..." class="border rounded px-2 py-1 text-sm w-full" />
        </div>
      </div>

      <!-- Count -->
      <div class="text-blue-700 font-semibold text-sm py-1">
        จำนวนที่จะ export:
        <span v-if="exportCount !== null">{{ exportCount.toLocaleString() }} รายการ</span>
        <span v-else class="text-gray-400 font-normal">กำลังนับ...</span>
      </div>

      <!-- File settings -->
      <div class="grid grid-cols-2 gap-3">
        <div>
          <label class="block text-sm font-medium mb-1">รูปแบบไฟล์</label>
          <select v-model="fmt" class="border rounded px-3 py-2 w-full">
            <option value="xlsx">Excel (.xlsx)</option>
            <option value="csv">CSV (.csv)</option>
          </select>
        </div>
        <div>
          <label class="block text-sm font-medium mb-1">ชื่อไฟล์ <span class="text-gray-400 font-normal text-xs">(ไม่ใส่นามสกุล)</span></label>
          <input v-model="filename" placeholder="ทะเบียนครุภัณฑ์_2568" class="border rounded px-3 py-2 w-full" />
        </div>
      </div>

      <button @click="download" :disabled="loading || exportCount === 0"
        class="w-full bg-green-600 hover:bg-green-700 text-white rounded px-4 py-2 disabled:opacity-40 font-medium">
        {{ loading ? 'กำลังสร้างไฟล์...' : 'Export ข้อมูล' }}
      </button>
    </div>
  </div>`
}

// ════════════════════════════════════════════════════════════════════════════
// NavBar
// ════════════════════════════════════════════════════════════════════════════
const NavBar = {
  setup() {
    const isAdmin = computed(() => currentUser.value?.role === 'admin')
    async function logout() {
      await api('POST', '/auth/logout')
      currentUser.value = null
      goTo('login')
    }
    return { isAdmin, logout, currentUser, page, goTo }
  },
  template: `
  <nav class="bg-white border-b shadow-sm px-4 py-2 flex items-center justify-between">
    <div class="flex items-center gap-1">
      <span class="font-bold text-blue-700 mr-4 text-base">ทะเบียนครุภัณฑ์</span>
      <button @click="goTo('search')" :class="['nav-link px-3 py-1 text-sm rounded hover:bg-gray-100', page==='search'?'active':'']">ค้นหา</button>
      <button @click="goTo('add')" :class="['nav-link px-3 py-1 text-sm rounded hover:bg-gray-100', page==='add'?'active':'']">เพิ่มข้อมูล</button>
      <button v-if="isAdmin" @click="goTo('import')" :class="['nav-link px-3 py-1 text-sm rounded hover:bg-gray-100', page==='import'?'active':'']">นำเข้า</button>
      <button @click="goTo('export')" :class="['nav-link px-3 py-1 text-sm rounded hover:bg-gray-100', page==='export'?'active':'']">ส่งออก</button>
      <button @click="goTo('settings')" :class="['nav-link px-3 py-1 text-sm rounded hover:bg-gray-100', page==='settings'?'active':'']">ตั้งค่า</button>
      <button v-if="isAdmin" @click="goTo('admin')" :class="['nav-link px-3 py-1 text-sm rounded hover:bg-gray-100', page==='admin'?'active':'']">จัดการผู้ใช้</button>
      <button v-if="isAdmin" @click="goTo('audit')" :class="['nav-link px-3 py-1 text-sm rounded hover:bg-gray-100', page==='audit'?'active':'']">บันทึกกิจกรรม</button>
    </div>
    <div class="flex items-center gap-2 text-sm text-gray-500">
      <span>{{ currentUser?.display_name || currentUser?.username }}</span>
      <button @click="logout" class="border rounded px-2 py-1 text-xs hover:bg-gray-50">ออกจากระบบ</button>
    </div>
  </nav>`
}

// ════════════════════════════════════════════════════════════════════════════
// Root App
// ════════════════════════════════════════════════════════════════════════════
const App = {
  components: { NavBar, LoginPage, ForceChangePwPage, SearchPage, AddPage, ImportPage, ExportPage, SettingsPage, AdminPage, AuditLogPage },
  setup() {
    const isLoggedIn = computed(() => !!currentUser.value)

    // try to restore session on load
    onMounted(async () => {
      try {
        const user = await api('GET', '/auth/me')
        currentUser.value = user
        await loadLookups()
        goTo(user.force_change_pw ? 'force_pw' : 'search')
      } catch (_) { /* not logged in */ }
    })

    return { isLoggedIn, currentUser, page, toasts }
  },
  template: `
  <div>
    <!-- Toast container -->
    <div class="toast-container">
      <div v-for="t in toasts" :key="t.id" :class="['toast', 'toast-' + t.type]">{{ t.msg }}</div>
    </div>

    <template v-if="!isLoggedIn || page === 'login'">
      <login-page />
    </template>
    <template v-else-if="page === 'force_pw'">
      <force-change-pw-page />
    </template>
    <template v-else>
      <nav-bar />
      <main class="p-4">
        <search-page v-if="page === 'search'" />
        <add-page v-else-if="page === 'add'" />
        <import-page v-else-if="page === 'import'" />
        <export-page v-else-if="page === 'export'" />
        <settings-page v-else-if="page === 'settings'" />
        <admin-page v-else-if="page === 'admin'" />
        <audit-log-page v-else-if="page === 'audit'" />
      </main>
    </template>
  </div>`
}

createApp(App).mount('#app')
