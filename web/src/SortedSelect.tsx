import React from "react"
import { useTranslation } from "react-i18next"

type Choice = React.ReactElement<React.OptionHTMLAttributes<HTMLOptionElement>>

// Keep empty-value prompts first. Show the parent mandal alongside each village
// so the full roster can be sorted by village instead of by group.
export function SortedSelect({children,...props}: React.SelectHTMLAttributes<HTMLSelectElement>) {
  const {i18n}=useTranslation()
  const compare = new Intl.Collator(i18n.language,{sensitivity:"base", numeric:true}).compare
  const choices: {option:Choice; label:string; prompt:boolean}[]=[]
  function collect(nodes:React.ReactNode, group="") {
    React.Children.forEach(nodes,node=>{
      if (!React.isValidElement<React.OptionHTMLAttributes<HTMLOptionElement>>(node)) return
      if (node.type==="optgroup") {
        collect(node.props.children,node.props.label)
        return
      }
      const label=React.Children.toArray(node.props.children).join("").trim()
      const text=group ? label+" · "+group : label
      const option=React.cloneElement(node,{key:String(node.key ?? node.props.value ?? label)},text)
      choices.push({option,label:text,prompt:node.props.value===""})
    })
  }
  collect(children)
  choices.sort((a,b)=>Number(b.prompt)-Number(a.prompt) || compare(a.label,b.label))
  return <select {...props}>{choices.map(c=>c.option)}</select>
}
