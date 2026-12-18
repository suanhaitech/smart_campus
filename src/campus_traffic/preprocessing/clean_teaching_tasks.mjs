import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
import fs from 'node:fs'
const req=createRequire(process.argv[2]+'/package.json')
const {Workbook,SpreadsheetFile}=await import(pathToFileURL(req.resolve('@oai/artifact-tool')))
const book=Workbook.create()
const tables=JSON.parse(fs.readFileSync(0,'utf8'))
for(const [name,data] of Object.entries(tables)){
  const sheet=book.worksheets.add(name)
  const n=data[0].length
  const summary=n===3
  const body=sheet.getRangeByIndexes(0,0,data.length,n)
  body.values=data.map(row=>row.map(x=>x===''?null:x))
  body.format.font={name:'Helvetica Neue',size:10}
  body.format.verticalAlignment='center'
  body.format.rowHeight=summary?22:18
  const head=sheet.getRangeByIndexes(0,0,1,n)
  head.format.fill='#18455D'
  head.format.font={name:'Helvetica Neue',size:10,bold:true,color:'#FFFFFF'}
  head.format.rowHeight=26
  sheet.freezePanes.freezeRows(1)
  for(let j=0;j<n;j++){
    const width=summary?[29,15,68][j]:j>=72?[14,28,48,52,36,18,54,36][j-72]:
      [9,12,13,54,56,68,70].includes(j)?44:[6,31,34,39,40].includes(j)?32:Math.max(17,data[0][j].length*2.4+4)
    sheet.getCell(0,j).format.columnWidth=width
  }
  if(summary){
    sheet.getRange('B4').setNumberFormat('0.00%')
    sheet.getRange('A2:C4').format.fill='#DDF2ED'
    sheet.getRange('A6:C8').format.fill='#E6EFF7'
    sheet.showGridLines=false
  }else{
    if(n>72){
      sheet.getRange('BU1:CB1').format.fill='#086B66'
      const audit=sheet.getRangeByIndexes(1,72,data.length-1,8)
      audit.format.wrapText=true
      audit.format.rowHeight=54
    }
    const table=sheet.tables.add(body,true,'Tasks'+book.worksheets.items.length)
    table.style='TableStyleLight9'
    table.showFilterButton=true
  }
}
book.recalculate()
if(tables['清洗统计']){
 console.log((await book.inspect({kind:'region',sheetId:'清洗统计',range:'A1:B5',maxChars:350})).ndjson)
 const preview=await book.render({sheetName:'清洗统计',range:'A1:C15',scale:1,format:'png'})
 fs.writeFileSync(process.argv[3]+'.png',new Uint8Array(await preview.arrayBuffer()))
}
await (await SpreadsheetFile.exportXlsx(book)).save(process.argv[3])

