import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
import fs from 'node:fs'
const req = createRequire(process.argv[2] + '/package.json')
const {Workbook, SpreadsheetFile} = await import(pathToFileURL(req.resolve('@oai/artifact-tool')))
const book = Workbook.create()
const data = JSON.parse(fs.readFileSync(0, 'utf8'))
const widths = {
  Sheet1: [15,36,17,11,58,20,36,26,23,44,16,15,10,15,14],
  排课来源: [15,16,39,40,36,67,52,25],
}
for (const [name, rows] of Object.entries(data)) {
  const sheet = book.worksheets.add(name)
  const main = name === 'Sheet1'
  const size = widths[name]
  const body = sheet.getRangeByIndexes(0,0,rows.length,size.length)
  body.values = rows
  body.format.font = {name:'Helvetica Neue',size:10}
  body.format.verticalAlignment = 'center'
  body.format.rowHeight = 19
  size.forEach((w,i) => {sheet.getCell(0,i).format.columnWidth = w})
  sheet.getRangeByIndexes(1, main ? 6 : 2,rows.length-1,main ? 3 : 2).setNumberFormat('@')
  const header = body.getRow(0)
  header.format.fill = main ? '#174660' : '#11645F'
  header.format.font = {name:'Helvetica Neue',size:10,bold:true,color:'#FFFFFF'}
  header.format.rowHeight = 25
  sheet.freezePanes.freezeRows(1)
  const table = sheet.tables.add(body,true,main ? 'Schedule' : 'TaskSources')
  table.style = main ? 'TableStyleLight9' : 'TableStyleLight11'
  table.showFilterButton = true
}
book.recalculate()
console.log((await book.inspect({kind:'region',sheetId:'Sheet1',range:'K1:O4',maxChars:350})).ndjson)
const preview = await book.render({sheetName:'Sheet1',range:'J1:O6',scale:1,format:'png'})
fs.writeFileSync(process.argv[3]+'.png',new Uint8Array(await preview.arrayBuffer()))
await (await SpreadsheetFile.exportXlsx(book)).save(process.argv[3])
