from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title='LACLI Deadlink Checker', page_icon='💀')

st.title('💀 LACLI Deadlink Checker')
st.write('Upload the LACLI spreadsheet as an `.xlsx` file below to run the report.')
st.write(
    'No need to alter the spreadsheet: the '
    'checker expects column headers on **row 3** and data starting on '
    '**row 4**. The checker will try a URL for 8 seconds before timing out and moving on.'
)

uploaded_file = st.file_uploader('Choose an Excel file', type=['xlsx'])

headers = {'User-Agent': 'Mozilla/5.0 (compatible; LinkChecker/1.0)'}


def check_url(url: str, timeout: float = 8.0) -> str:
  if not url.startswith(('http://', 'https://')):
    return 'invalid_scheme'
  try:
    with requests.get(
        url, headers=headers, timeout=timeout, allow_redirects=True, stream=True
    ) as resp:
      code = resp.status_code
      if 200 <= code < 300:
        return f'active ({code})'
      if code in (404, 410):
        return f'dead ({code})'
      if code in (401, 403, 429):
        return f'blocked / auth required ({code})'
      if 500 <= code < 600:
        return f'server error ({code})'
      return f'other ({code})'
  except requests.Timeout:
    return 'timeout'
  except requests.RequestException as exc:
    return f'error ({type(exc).__name__})'


def process_single_row(index: int, raw_url) -> tuple[int, str]:
  url = '' if pd.isna(raw_url) else str(raw_url).strip()
  return index, check_url(url)


if uploaded_file is not None:
  df = pd.read_excel(
      uploaded_file,
      header=2,
      usecols=['Resource_Title', 'URL'],
  )
  st.success(f'Loaded {len(df):,} rows.')

  if st.button('Run Deadlink Report', type='primary'):
    progress_bar = st.progress(0)
    status_text = st.empty()

    total_rows = len(df)
    statuses = [None] * total_rows
    completed = 0

    with ThreadPoolExecutor(max_workers=20) as executor:
      futures = {
          executor.submit(process_single_row, idx, row['URL']): idx
          for idx, row in df.iterrows()
      }

      for future in as_completed(futures):
        idx, status = future.result()
        statuses[idx] = status
        completed += 1

        if completed % 10 == 0 or completed == total_rows:
          progress_bar.progress(completed / total_rows)
          status_text.text(f'Processed {completed:,} of {total_rows:,} rows...')

    # Excel row 3 holds column headers (0-indexed header=2), so data row 0 is row 4
    excel_rows = [i + 4 for i in range(total_rows)]

    report_df = pd.DataFrame({
        'Row': excel_rows,
        'Resource Title': df['Resource_Title'],
        'URL': df['URL'],
        'Link Status': statuses,
    })
    status_text.text('Report complete!')

    csv_data = report_df.to_csv(index=False).encode('utf-8-sig')

    st.download_button(
        label='⬇️ Download Completed Report (.csv)',
        data=csv_data,
        file_name='lacli_deadlink_report.csv',
        mime='text/csv',
    )